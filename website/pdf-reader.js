// SPDX-License-Identifier: AGPL-3.0-or-later
// Read vector geometry and text in page coordinates without uploading the PDF.
import * as mu from './runtime/mupdf.js';

function drawings(page) {
  const items = [];
  function collect(path, matrix, type) {
    if (items.length >= 50000) throw Error('complex page');
    let x0=Infinity, y0=Infinity, x1=-Infinity, y1=-Infinity, curve=false;
    const [a,b,c,d,e,f] = matrix;
    function point(x,y) {
      const u=a*x+c*y+e, v=b*x+d*y+f;
      x0=Math.min(x0,u); x1=Math.max(x1,u);
      y0=Math.min(y0,v); y1=Math.max(y1,v);
    }
    const lines=[];
    let segments=0;
    let last;
    path.walk({
      moveTo(x,y) { point(x,y); last=[a*x+c*y+e,b*x+d*y+f]; },
      lineTo(x,y) {
        segments++;
        point(x,y);
        const next=[a*x+c*y+e,b*x+d*y+f];
        if (type==='s' && last) {
          if (items.length+lines.length>=50000) throw Error('complex page');
          lines.push([type,false,Math.min(last[0],next[0]),Math.min(last[1],next[1]),
                      Math.max(last[0],next[0]),Math.max(last[1],next[1])]);
        }
        last=next;
      },
      curveTo(x,y,u,v,s,t) { curve=true; point(x,y); point(u,v); point(s,t); }
    });
    if (!curve && lines.length>1) {
      for (const line of lines) items.push(line);
    } else if (x0 <= x1) items.push([type,curve || (type==='f' && segments>=6 && x1-x0>y1-y0),x0,y0,x1,y1]);
  }
  let remaining = 4000000;
  function collectImage(image, matrix) {
    const [a,b,c,d,x,y] = matrix;
    if (items.length >= 50000) throw Error('complex page');
    const w=image.getWidth(), h=image.getHeight();
    if (a<=0 || d<=0 || Math.abs(b)>.01 || Math.abs(c)>.01 ||
        w<4 || h<4 || w>256 || h>256) return;
    if (w*h > remaining) return;
    const softMask=image.getMask();
    const pix=(softMask || image).toPixmap();
    try {
      if ((!softMask && !pix.getAlpha()) || pix.getWidth()!==w || pix.getHeight()!==h) return;
      remaining-=w*h;
      const pixels=pix.getPixels(), n=pix.getNumberOfComponents();
      let mask='';
      for (let i=n-1;i<pixels.length;i+=n) mask+=pixels[i]>127?'1':'0';
      items.push(['image',[w,h,mask],x,y,x+a,y+d]);
    } finally { pix.destroy(); softMask?.destroy(); }
  }
  const device = new mu.Device({
    fillImage:collectImage,
    fillImageMask:collectImage,
    fillPath(path, evenOdd, matrix) { collect(path,matrix,'f'); },
    strokePath(path, stroke, matrix) { collect(path,matrix,'s'); }
  });
  try { page.run(device,mu.Matrix.identity); device.close(); }
  finally { device.destroy(); }
  return items;
}

function text(page) {
  const data=page.toStructuredText('preserve-whitespace,preserve-ligatures');
  const spans=[], words=[];
  let span, word, count=0;
  function endWord() {
    if (word) words.push(word);
    word=null;
  }
  try {
    data.walk({
      beginLine() { span=null; },
      onChar(c,origin,font,size,q) {
        if (++count>50000) throw Error('complex text');
        const name=font.getName();
        if (span?.font !== name || span.size !== size) {
          span={font:name,size,origin,chars:[]};
          spans.push(span);
        }
        const bbox=[q[0],q[1],q[6],q[7]];
        span.chars.push({c,origin,bbox});
        if (/\s/.test(c)) endWord();
        else if (!word) word=[...bbox,c];
        else {
          word[2]=Math.max(word[2],bbox[2]);
          word[3]=Math.max(word[3],bbox[3]);
          word[4]+=c;
        }
      },
      endLine:endWord
    });
    return {spans,words};
  } finally { data.destroy(); }
}

export function openScorePDF(buffer) {
  const doc=mu.Document.openDocument(new Uint8Array(buffer),'application/pdf');
  let page;
  return {
    count:()=>doc.needsPassword() ? -1 : doc.countPages(),
    preview(i, maxWidth, maxHeight) {
      const original = doc.loadPage(i);
      try {
        const [x,y,r,b] = original.getBounds();
        const width = r-x, height = b-y;
        const ratio = Math.min(maxWidth/width, maxHeight/height);
        const pix = original.toPixmap(mu.Matrix.scale(ratio,ratio),mu.ColorSpace.DeviceRGB);
        try {
          return {width, height, jpeg:pix.asJPEG(86)};
        } finally { pix.destroy(); }
      } finally { original.destroy(); }
    },
    raster(i) {
      page?.destroy();
      page=doc.loadPage(i);
      const [x,y,r,b]=page.getBounds();
      const scale=Math.min(4,2400/(r-x),3200/(b-y));
      const pix=page.toPixmap(mu.Matrix.scale(scale,scale),mu.ColorSpace.DeviceGray);
      try {
        return {pixels:pix.getPixels().slice(),width:pix.getWidth(),scale};
      } finally { pix.destroy(); }
    },
    read(i) {
      page?.destroy();
      page=doc.loadPage(i);
      const bounds=page.getBounds();
      return JSON.stringify({width:bounds[2]-bounds[0],drawings:drawings(page),...text(page)});
    },
    clip(left,top,right,bottom) {
      const box=[Math.floor(left*2), Math.floor(top*2), Math.ceil(right*2), Math.ceil(bottom*2)];
      if ((box[2]-box[0])*(box[3]-box[1])>2500000) throw Error('large crop');
      const pix=new mu.Pixmap(mu.ColorSpace.DeviceGray,box,false);
      const dev=new mu.DrawDevice(mu.Matrix.identity,pix);
      try {
        pix.clear(255);
        page.run(dev,mu.Matrix.scale(2,2));
        dev.close();
        return pix.asPNG().slice();
      } finally { dev.destroy(); pix.destroy(); }
    },
    close() { page?.destroy(); doc.destroy(); }
  };
}
