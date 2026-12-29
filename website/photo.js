// Fit four paper edges independently. Reject cropped pages and isolated
// bright objects instead of extrapolating a missing corner from the others.
function paperCorners(pixels, width, height) {
  function edge(vertical, reverse) {
    const span = vertical ? height : width, depth = vertical ? width : height;
    const stride = vertical ? 1 : width, step = reverse ? -stride : stride;
    const points = [];
    for (let i=0; i<96; i++) {
      const x = Math.round(span*(.17+.66*i/95));
      const base = (vertical ? x*width : x) + (reverse ? depth-1 : 0)*stride;
      const value = j => pixels[base+j*step];
      if (value(1)>155) continue;
      for (let j=4; j<depth*.28; j++) {
        const outside = value(j-3), inside = value(j+3);
        if (inside<102 || inside-outside<48 || value(j+6)<inside-24) continue;
        // Interpolate the edge at half contrast.
        const mid = (outside+inside)/2;
        let k=j-2;
        while (k<j+3 && value(k)<mid) k++;
        const pos = k-1+(mid-value(k-1))/(value(k)-value(k-1));
        points.push([x,reverse ? depth-1-pos : pos]);
        break;
      }
    }
    if (points.length<72) return null;
    // Median slope from well-separated samples resists desk texture.
    const median = a => a.sort((a,b)=>a-b)[Math.floor(a.length/2)];
    const slopes = [];
    for (let i=0; i<points.length-36; i++) {
      const [x,y]=points[i], [u,v]=points[i+36];
      slopes.push((v-y)/(u-x));
    }
    const m=median(slopes), b=median(points.map(([x,y])=>y-m*x));
    const line=points.filter(([x,y])=>Math.abs(y-m*x-b)<Math.max(2,depth*.002));
    if (line.length<68 || Math.abs(m)>.28) return null;
    const mean = axis => line.reduce((s,p)=>s+p[axis],0)/line.length;
    const x0=mean(0), y0=mean(1);
    const slope=line.reduce((s,[x,y])=>s+(x-x0)*(y-y0),0) /
                line.reduce((s,[x])=>s+(x-x0)**2,0);
    return [slope,y0-slope*x0];
  }
  const left=edge(true,false), right=edge(true,true);
  if (!left || !right) return null;
  const top=edge(false,false), bottom=edge(false,true);
  if (!top || !bottom) return null;
  function cross([m,b],[n,c]) {
    const x=(m*c+b)/(1-m*n);
    return [x,n*x+c];
  }
  const corners=[cross(left,top),cross(right,top),cross(right,bottom),cross(left,bottom)];
  if (corners.some(([x,y])=>x<1 || y<1 || x>width-2 || y>height-2)) return null;
  const [a,b,c,d]=corners;
  if (Math.min(b[0]-a[0],c[0]-d[0])<.57*width ||
      Math.min(d[1]-a[1],c[1]-b[1])<.57*height) return null;
  return corners;
}

// Estimate local paper brightness independently of dark notes. Interpolate
// between tiles so a gradual shadow doesn't introduce artificial staff lines.
function liftShadow(pixels,w,h) {
  const tile=Math.max(40,Math.round(Math.min(w,h)/18));
  const nx=Math.ceil(w/tile), ny=Math.ceil(h/tile);
  const paper=new Float32Array(nx*ny);
  for (let j=0;j<ny;j++) for (let i=0;i<nx;i++) {
    const sample=[];
    for (let y=j*tile;y<Math.min(h,(j+1)*tile);y+=4)
      for (let x=i*tile;x<Math.min(w,(i+1)*tile);x+=4) sample.push(pixels[y*w+x]);
    sample.sort((a,b)=>a-b);
    paper[j*nx+i]=Math.max(96,sample[Math.floor(.8*sample.length)]);
  }
  for (let y=0;y<h;y++) {
    const v=Math.max(0,y/tile-.5), j=Math.floor(v), f=v-j;
    const light=i=>paper[j*nx+i]*(1-f)+paper[Math.min(j+1,ny-1)*nx+i]*f;
    for (let x=0;x<w;x++) {
      const u=Math.max(0,x/tile-.5), i=Math.floor(u), t=u-i;
      const white=light(i)*(1-t)+light(Math.min(i+1,nx-1))*t;
      pixels[y*w+x]=Math.min(255,Math.round(255*pixels[y*w+x]/white));
    }
  }
}

function rectifyPhoto(pixels, stride, [a,b,c,d]) {
  const length=(p,q)=>Math.hypot(p[0]-q[0],p[1]-q[1]);
  const w=(length(a,b)+length(d,c))/2, h=(length(a,d)+length(b,c))/2;
  const scale=Math.min(2400/w,3200/h,1.5);
  const width=Math.round(w*scale), height=Math.round(h*scale);
  // Inverse map from a unit square to the observed quadrilateral.
  const dx=b[0]-c[0], dy=b[1]-c[1], ex=d[0]-c[0], ey=d[1]-c[1];
  const sx=a[0]-d[0]-dx, sy=a[1]-d[1]-dy, det=dx*ey-ex*dy;
  const g=(sx*ey-ex*sy)/det, k=(dx*sy-sx*dy)/det;
  const out=new Uint8Array(width*height);
  const ax=b[0]*(1+g)-a[0], ay=b[1]*(1+g)-a[1];
  const bx=d[0]*(1+k)-a[0], by=d[1]*(1+k)-a[1];
  for (let y=0;y<height;y++) {
    const v=(y+.5)/height;
    for (let x=0;x<width;x++) {
      const u=(x+.5)/width, z=1+g*u+k*v;
      const px=(a[0]+ax*u+bx*v)/z, py=(a[1]+ay*u+by*v)/z;
      const i=Math.floor(px), j=Math.floor(py);
      const f=px-i, t=py-j, p=j*stride+i;
      out[y*width+x]=Math.round((1-t)*((1-f)*pixels[p]+f*pixels[p+1])+
                                 t*((1-f)*pixels[p+stride]+f*pixels[p+stride+1]));
    }
  }
  liftShadow(out,width,height);
  // Restore contrast at thin stems after resampling. Do not sharpen
  // the page preview a second time when it is scaled for display.
  const sharp=out.slice();
  for (let y=1;y<height-1;y++) for (let x=1;x<width-1;x++) {
    const i=y*width+x;
    const mean=(out[i-1]+out[i+1]+out[i-width]+out[i+width])/4;
    sharp[i]=Math.min(255,Math.max(0,Math.round(out[i]+.65*(out[i]-mean))));
  }
  return {pixels:sharp,width,height};
}
