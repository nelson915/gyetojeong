// Find horizontal five-line staves independently of clefs, notes and rhythm.
// Work on the same bounded page preview used to place the manual guides.
function detectLayout(image,upperOnly){
  const canvas=document.createElement('canvas');
  const w=canvas.width=image.naturalWidth, h=canvas.height=image.naturalHeight;
  const ctx=canvas.getContext('2d');
  ctx.drawImage(image,0,0);
  const pixels=ctx.getImageData(0,0,w,h).data;
  const gray=new Uint8Array(w*h);
  for(let i=0;i<gray.length;i++){
    const j=4*i;
    gray[i]=(pixels[j]*77+pixels[j+1]*150+pixels[j+2]*29)>>8;
  }
  // Bridge short gaps from compression without changing the x coordinates.
  const lines=[];
  for(let y=0;y<h;y++){
    let start=0,last=-20,left=0,right=0;
    const row=y*w;
    for(let x=0;x<w;x++){
      const i=row+x;
      if(gray[i]>205 || gray[i]>145 && gray[i]+23>Math.max(gray[i-w*3]??0,gray[i+w*3]??0)) continue;
      if(x-last>5) start=x;
      last=x;
      if(x-start>right-left){left=start;right=x}
    }
    if(right-left<w*.32) continue;
    const prev=lines.at(-1);
    // Downsampling can split one horizontal line into two dark edges.
    if(prev && prev.end>=y-2){
      prev.end=y;
      if(right-left>prev.right-prev.left) Object.assign(prev,{left,right});
    }else lines.push({start:y,end:y,left,right});
  }
  for(const l of lines) l.y=(l.start+l.end)/2;
  const staves=[];
  for(let i=0;i+4<lines.length;i++){
    const group=lines.slice(i,i+5), top=group[0].y, bottom=group[4].y;
    const gap=(bottom-top)/4;
    const aligned=(l,j)=>Math.abs(l.y-top-j*gap)<=Math.max(1,gap*.13);
    if(gap<4 || !group.every(aligned)) continue;
    // Six equally spaced lines generally belong to guitar tablature.
    if(lines[i+5] && aligned(lines[i+5],5)){i+=5;continue}
    const median=field=>group.map(l=>l[field]).sort((a,b)=>a-b)[2];
    const left=median('left'),right=median('right');
    if(right-left<10*gap) continue;
    staves.push({left,right,top,bottom,gap});
    i+=4;
  }

  function vertical(x,from,to,wide=false){
    let dark=0;
    const a=Math.ceil(from), b=Math.floor(to);
    for(let y=a;y<=b;y++){
      const i=y*w+x;
      if(gray[i]<196 || wide && (gray[i-1]<196 || gray[i+1]<196)) dark++;
    }
    return dark/Math.max(1,b-a+1);
  }
  function connected(a,b){
    const g=a.gap;
    if(Math.abs(b.gap-g)>.2*g || b.top-a.bottom<g || b.top-a.bottom>18*g) return false;
    for(const edge of ['left','right']){
      if(Math.abs(a[edge]-b[edge])>2*g) continue;
      for(let x=Math.max(0,Math.round(a[edge]-g));x<Math.min(w,a[edge]+g);x++)
        if(vertical(x,a.bottom,b.top,true)>.85) return true;
    }
    return false;
  }

  function bars(s,lower){
    const {left,right,top,bottom,gap:g}=s;
    const candidates=[];
    // Reject stems ending in a solid note head or protruding above the staff.
    for(let x=Math.round(left+4*g);x<right-1.5*g;x++){
      // A shared piano bar crosses the gap. A time digit (e.g. 4/4)
      // finishes at the bottom line, even if it looks like a full stem.
      const shared=lower && vertical(x,bottom,lower.top,true)>.8 &&
        vertical(x,top,bottom,true)>.8 && vertical(x,lower.top,lower.bottom,true)>.8;
      if(!shared && (vertical(x,top,bottom)<.94 || lower && x<left+7*g)) continue;
      const above=top>=.65*g && vertical(x,top-.65*g,top-.28*g,true)>.75;
      const below=bottom+.65*g<h && vertical(x,bottom+.28*g,bottom+.65*g,true)>.75;
      const through=shared || (bottom+7*g<h && vertical(x,bottom,bottom+7*g,true)>.96) ||
                    (top>7*g && vertical(x,top-7*g,top,true)>.96);
      if(!through && (above || below)) continue;
      if(!through && [top,top+.48*g,bottom-.48*g,bottom].some(y=>[-1,1].some(dir=>{
        let ink=0,total=0;
        for(let dx=Math.ceil(.28*g);dx<=.9*g;dx++){
          for(let dy=-Math.ceil(.33*g);dy<=Math.ceil(.33*g);dy++){
            const row=(y+dy-top)/g;
            if(Math.abs(row-Math.round(row))<.115) continue;
            total++;
            if(gray[Math.round(y+dy)*w+x+dir*dx]<170) ink++;
          }
        }
        return ink>total*.55;
      }))) continue;
      const prev=candidates.at(-1);
      if(prev && x-prev.end<g) prev.end=x;
      else candidates.push({start:x,end:x});
    }
    return candidates.map(c=>(c.start+c.end)/(2*w));
  }
  const linked=staves.map((s,i)=>i>0 && connected(staves[i-1],s));
  return staves.flatMap((s,i)=>upperOnly && linked[i] ? [] :
    [{left:s.left/w,right:s.right/w,top:s.top/h,bottom:s.bottom/h,
      cuts:bars(s,linked[i+1] && staves[i+1])}]);
}
