(() => {
  const paper=document.getElementById('paper');
  if(!paper)return;
  function fit(){
    if(paper.hidden || !paper.parentElement.clientWidth)return;
    const scale=Math.min(1,paper.parentElement.clientWidth/794);
    for(const page of paper.children)page.style.zoom=scale;
  }
  function paginate(){
    const first=paper.querySelector('.leaf');
    if(!first || first.dataset.ready)return;
    first.dataset.ready='yes';
    let flow=first.querySelector('.flow');
    const parts=Array.from(flow.children);
    flow.replaceChildren();
    function nextPage(){
      const page=first.cloneNode(false);
      flow=document.createElement('div');
      flow.className='flow';
      page.append(flow,first.querySelector('.footline').cloneNode(true));
      paper.append(page);
    }
    function overflow(){
      return flow.scrollHeight>flow.clientHeight+1;
    }
    function place(block){
      flow.append(block);
      if(!overflow())return;
      block.remove();
      const canSplit=block.matches('.part') && block.textContent.length>320;
      if(!canSplit){
        if(flow.children.length)nextPage();
        flow.append(block);
        return;
      }
      const list=block.querySelector('ul');
      if(list){
        const items=Array.from(list.children);
        list.replaceChildren();
        flow.append(block);
        let current=list;
        for(const item of items){
          current.append(item);
          if(overflow()){
            item.remove();
            if(!current.children.length)current.parentElement.remove();
            nextPage();
            const copy=block.cloneNode(true);
            current=copy.querySelector('ul');
            current.replaceChildren(item);
            flow.append(copy);
          }
        }
        return;
      }
      let text=block.querySelector('p').textContent;
      while(text.length){
        const fragment=block.cloneNode(true);
        const body=fragment.querySelector('p');
        flow.append(fragment);
        body.textContent=text;
        if(!overflow())break;
        let lo=0,hi=text.length;
        while(lo<hi){
          const mid=Math.ceil((lo+hi)/2);
          body.textContent=text.slice(0,mid);
          if(overflow())hi=mid-1;else lo=mid;
        }
        if(lo<120 && flow.children.length>1){
          fragment.remove();nextPage();continue;
        }
        if(!lo)break;
        let stop=lo;
        if(text.length-lo<95 && lo>220)stop-=95;
        const space=text.slice(0,stop).search(/\s\S*$/);
        if(space>stop-65 && space>0)stop=space;
        body.textContent=text.slice(0,stop).trimEnd();
        text=text.slice(stop).trimStart();
        if(text)nextPage();
      }
    }
    parts.forEach(place);
    const pages=paper.querySelectorAll('.leaf');
    pages.forEach((page,i)=>page.querySelector('.footline b').textContent='Pág. '+(i+1)+' de '+pages.length);
    fit();
  }
  window.paginarSolicitud=paginate;
  window.addEventListener('resize',fit);
  window.addEventListener('afterprint',fit);
  if(!paper.hidden)paginate();
})();
