// One decoded page at a time. Coordinates are fractions of the uncropped page.
const pageViewer = (() => {
  const pages = state.source?.pages;
  const toggle = $('#togglePage'), panel = $('#pageViewer');
  const viewport = $('#pageWindow'), image = $('#pageImage'), list = $('#pageList');
  const view = state.workspace;
  toggle.hidden = $('#sharePages').hidden = !pages?.length;
  if (!pages?.length) {
    view.fullPage = false;
    return {sync() {}};
  }

  let current = -1, lastBar, target, drag;
  view.zoom ??= 1;
  pages.forEach((_, i) => list.add(new Option((i+1)+' / '+pages.length+'쪽', i)));
  function center() {
    return [(viewport.scrollLeft+viewport.clientWidth/2)/image.width,
            (viewport.scrollTop+viewport.clientHeight/2)/image.height];
  }
  function size(point) {
    if (!image.naturalWidth || !viewport.clientWidth) return;
    const scale = view.zoom || Math.min(1, viewport.clientHeight*image.naturalWidth/
                                            (viewport.clientWidth*image.naturalHeight));
    image.style.width = "100%";
    $('#pageSheet').style.width = Math.floor(viewport.clientWidth*scale)+'px';
    $('#pageScale').textContent = Math.round(scale*100)+'%';
    $('#zoomIn').disabled = scale >= 4;
    $('#zoomOut').disabled = scale <= .5;
    viewport.scrollLeft = point[0]*image.width-viewport.clientWidth/2;
    viewport.scrollTop = point[1]*image.height-viewport.clientHeight/2;
  }
  function zoom(delta) {
    const point = center();
    const scale = view.zoom || image.width/viewport.clientWidth;
    view.zoom = Math.max(.5, Math.min(4, Math.round((scale+delta)*4)/4));
    size(point);
  }
  $('#zoomIn').onclick = () => zoom(.25);
  $('#zoomOut').onclick = () => zoom(-.25);
  $('#fitWidth').onclick = () => { view.zoom = 1; size(target); };
  $('#fitPage').onclick = () => { view.zoom = 0; size([0,0]); };
  $('#locateBar').onclick = () => size(target);
  image.onload = () => size(target);
  new ResizeObserver(() => {
    if (view.fullPage && viewport.clientWidth) size(target);
  }).observe(viewport);

  function go(page) {
    const first = scoreBars().findIndex(bar =>
      Number(source?.points[bar.index]?.[0].split('-')[0]) === page+1);
    if (first >= 0) view.bar = first;
    view.page = page;
    lastBar = view.bar;
    renderWorkspace();
  }
  list.onchange = () => go(list.selectedIndex);
  $('#prevPage').onclick = () => go(current-1);
  $('#nextPage').onclick = () => go(current+1);
  toggle.onclick = () => {
    view.fullPage = !view.fullPage;
    renderWorkspace();
  };

  // Native touch scrolling on phones, pointer capture for desktop dragging.
  viewport.onpointerdown = e => {
    if (e.target.closest('.notePin,.writeArea') || e.pointerType !== 'mouse' || e.button !== 0) return;
    viewport.setPointerCapture(e.pointerId);
    drag = [e.clientX+viewport.scrollLeft, e.clientY+viewport.scrollTop];
    viewport.classList.add('dragging');
  };
  viewport.onpointermove = e => {
    if (!drag) return;
    viewport.scrollLeft = drag[0]-e.clientX;
    viewport.scrollTop = drag[1]-e.clientY;
  };
  viewport.onlostpointercapture = () => {
    drag = null;
    viewport.classList.remove('dragging');
  };

  function sync(bars, ordinal, key) {
    const [page, system] = key?.split('-') || [];
    const changed = lastBar !== ordinal;
    if (changed && page) view.page = Number(page)-1;
    lastBar = ordinal;
    view.page ??= 0;
    panel.hidden = !view.fullPage;
    toggle.textContent = view.fullPage ? (key ? '오선만 보기' : '원본 닫기') : '전체 악보';
    toggle.setAttribute('aria-pressed', String(!!view.fullPage));
    if (panel.hidden) return;
    const index = view.page;
    const anchor = Number(page) === index+1 && pages[index].anchors[system];
    $('#locateBar').hidden = !anchor;
    target = [.5, 0];
    if (anchor) {
      const bar = bars[ordinal];
      const x = source.points[bar.index][1];
      const end = source.points[bar.index+bar.notes.length-1];
      target = [anchor[0]+anchor[2]*(x+(end[0] === key ? end[1] : x))/200, anchor[1]];
    }
    if (current !== index) {
      current = list.selectedIndex = index;
      $('#prevPage').disabled = index === 0;
      $('#nextPage').disabled = index === pages.length-1;
      image.alt = '원본 악보 '+(index+1)+'쪽';
      image.src = 'data:image/jpeg;base64,'+pages[index].jpeg;
    } else if (changed) size(target);
  }
  return {sync};
})();
