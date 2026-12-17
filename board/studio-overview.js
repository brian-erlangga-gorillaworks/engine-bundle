"use strict";

// Only the companion loopback server can provide screenshot bytes. File imports
// supply text and links but never trigger network requests for gallery images.
const renderOverview = (() => {
  const $ = id => document.getElementById(id);
  const text = value => typeof value==='string' ? value.trim() : '';
  const list = value => Array.isArray(value) ? value.filter(row=>row && typeof row==='object') : [];
  const count = value => Number.isSafeInteger(value) && value>=0;
  const join = (...values) => values.filter(Boolean).join(' · ');
  const date = value => {
    if (!text(value)) return '';
    const stamp=new Date(value);
    if(Number.isNaN(stamp.getTime())) return '';
    return stamp.toLocaleString(undefined,{year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
  };
  let sourceKey, galleryKey, reportKey, currentId, selectedShot=0, shots=[];
  const modal=$('shotDialog');
  function view(overview) {
    $('overview').hidden=!overview;
    $('floorView').hidden=overview;
    document.body.classList.toggle('overview-open',overview);
    press($('showOverview'),overview);
    press($('showFloor'),!overview);
  }
  $('showOverview').onclick=()=>view(true);
  $('showFloor').onclick=()=>view(false);
  $('goProofs').onclick=()=>{
    view(false);
    $('evidence').tabIndex=-1;
    $('evidence').focus();
    $('evidence').scrollIntoView({block:'center'});
  };
  $('copyBrief').onclick=async()=>{
    const body=$('briefText');
    try {
      await navigator.clipboard.writeText(body.textContent);
      $('copyState').textContent='Copied';
    } catch {
      $('fullBrief').open=true;
      body.focus();
      const selection=window.getSelection();
      selection.selectAllChildren(body);
      $('copyState').textContent='Selected · Copy manually';
    }
    setTimeout(()=>{$('copyState').textContent='';},4500);
  };
  function imageMetadata(item) {
    const revision=text(item.revision);
    const dimensions=count(item.width) && count(item.height)?item.width+' × '+item.height:'';
    return join(text(item.scope) || 'Scope unspecified',text(item.issue),
      revision?'Rev '+revision.slice(0,12):'Revision unavailable',date(item.capturedAt),dimensions);
  }
  function drawImage(node,item) {
    node.alt=text(item.title);
    node.hidden=false;
    node.onerror=()=>{
      node.hidden=true;
      const message='This screenshot could not be loaded.';
      if(node===$('galleryImage')) {
        $('galleryEmpty').textContent=message;
        $('galleryEmpty').hidden=false;
        $('openShot').disabled=true;
      } else $('shotDetails').textContent=message;
    };
    node.src=item.url;
  }
  function selectShot(index) {
    if(!shots.length) return;
    selectedShot=(index+shots.length)%shots.length;
    const item=shots[selectedShot];
    currentId=item.id;
    $('galleryEmpty').hidden=true;
    $('openShot').disabled=false;
    $('shotCount').textContent=(selectedShot+1)+' / '+shots.length;
    $('galleryName').textContent=$('shotName').textContent=text(item.title);
    $('galleryDescription').textContent=text(item.caption);
    $('galleryMeta').textContent=imageMetadata(item);
    $('galleryMeta').title=text(item.revision);
    $('shotDetails').textContent=join(text(item.caption),imageMetadata(item));
    drawImage($('galleryImage'),item);
    if(modal.open) drawImage($('expandedImage'),item);
    const strip=$('galleryStrip');
    [...strip.children].forEach((b,i)=>press(b,i===selectedShot));
    const selected=strip.children[selectedShot];
    strip.scrollLeft=selected.offsetLeft-strip.firstElementChild.offsetLeft-(strip.clientWidth-selected.clientWidth)/2;
    if(strip.contains(document.activeElement)) selected.focus({preventScroll:true});
  }
  $('openShot').onclick=()=>{
    if (!shots.length) return;
    modal.showModal();
    drawImage($('expandedImage'),shots[selectedShot]);
  };
  $('galleryImage').onclick=()=>$('openShot').click();
  $('expandedImage').onclick=$('closeShot').onclick=()=>modal.close();
  for(const container of [$('gallery'),modal]) {
    container.querySelector('.shot-prev').onclick=()=>selectShot(selectedShot-1);
    container.querySelector('.shot-next').onclick=()=>selectShot(selectedShot+1);
    container.onkeydown=e=>{
      if (e.altKey || e.ctrlKey || e.metaKey || !shots.length) return;
      switch(e.key) {
        case 'ArrowLeft': selectShot(selectedShot-1); break;
        case 'ArrowRight': selectShot(selectedShot+1); break;
        case 'Home': selectShot(0); break;
        case 'End': selectShot(shots.length-1); break;
        default: return;
      }
      e.preventDefault();
    };
  }
  function gallery(raw) {
    const next=mode==='live'?list(raw.gallery).filter(item=>
      typeof item.id==='string' && /^[a-z0-9][a-z0-9_-]{0,63}$/.test(item.id)
      && item.url==='/api/screenshots/'+item.id && text(item.title)):[];
    const signature=JSON.stringify(next);
    if (galleryKey===signature) return;
    galleryKey=signature;
    shots=next;
    const strip=$('galleryStrip');
    strip.replaceChildren();
    $('overview').classList.toggle('no-gallery',!shots.length);
    for(const arrow of document.querySelectorAll('.shot-prev,.shot-next')) arrow.hidden=shots.length<2;
    if (!shots.length) {
      if(modal.open) modal.close();
      for(const image of [$('galleryImage'),$('expandedImage')]) image.removeAttribute('src');
      return;
    }
    shots.forEach((item,index)=>{
      const button=el('button');
      button.setAttribute('aria-label',text(item.title));
      button.title=text(item.title);
      const img=el('img');
      img.alt='';
      img.loading='lazy';
      img.onerror=()=>{img.hidden=true;};
      img.src=item.url;
      button.append(img,el('span',index+1));
      button.onclick=()=>selectShot(index);
      strip.append(button);
    });
    selectShot(Math.max(0,shots.findIndex(item=>item.id===currentId)));
  }
  function delivery(d) {
    const box=$('delivery');
    box.replaceChildren();
    if (d.available!==true || !count(d.total) || !count(d.done) || d.done>d.total) {
      box.append(el('h3','Issue delivery'),el('p','No complete issue inventory was supplied.'));
      return;
    }
    const headline=el('div',null,'delivery-total');
    if(d.total) {
      const percentage=Math.round(1000*d.done/d.total)/10;
      headline.append(el('strong',percentage+'%'));
    }
    headline.append(el('span',d.done+' of '+d.total+' issues complete'));
    box.append(headline);
    if(d.total) {
      const progress=el('progress');
      progress.setAttribute('aria-label','Issue delivery');
      progress.max=d.total;
      progress.value=d.done;
      box.append(progress);
    }
    const scope=count(d.excluded)?d.excluded+' canceled or duplicate excluded':'Exclusions unspecified';
    box.append(el('p',join((d.total-d.done)+' open',scope)));
    box.append(el('small',join(text(d.source),date(d.capturedAt) || 'Capture time unavailable')));
    const breakdown=list(d.byStatus).filter(item=>count(item.count)).map(item=>text(item.status)+' '+item.count);
    const milestones=list(d.milestones);
    if (breakdown.length || text(d.scope) || milestones.length) {
      const details=el('details');
      details.append(el('summary',milestones.length?'Milestones and issue breakdown':'Issue scope and breakdown'),
        el('small',text(d.scope)),el('small',breakdown.join(' · ')));
      if (count(d.milestoneCoverage)) details.append(el('small',d.milestoneCoverage+' issues assigned to milestones'));
      for(const m of milestones) {
        if (!count(m.done) || !count(m.total)) continue;
        const line=el('div',null,'milestone');
        line.append(el('span',text(m.name) || 'Unassigned'),el('b',m.done+' / '+m.total));
        details.append(line);
      }
      box.append(details);
    }
  }
  const tone=status=>({proven:'pass',pending:'review',failed:'blocked',approved:'pass',held:'review'})[status] || 'info';
  function proofSummary(proof,review) {
    const box=$('proofSummary');
    box.replaceChildren(el('h3','Product proof'));
    const grid=el('div',null,'proof-grid');
    const labels={proven:'Proven',pending:'Owed',failed:'Failed'};
    for(const [key,label] of Object.entries(labels)) {
      const n=proof.counts?.[key];
      const block=el('div',null,tone(key));
      block.append(el('b',count(n)?n:'—'),label);
      grid.append(block);
    }
    box.append(grid);
    const demo=proof.demo;
    if (text(demo?.label)) {
      box.append(el('strong',text(demo.label),demo.status==='receipt-backed'?'pass':'review'));
      if (text(demo.reason)) box.append(el('p',text(demo.reason)));
    } else if (!proof.counts) box.append(el('p','No product checks were supplied.'));
    const summary=[['UI',proof.uiWorkflow],['Saved result',proof.persistedResult],['End-to-end',proof.endToEnd],['Review',review.disposition]];
    box.append(el('small',summary.map(([name,status])=>name+' '+(text(status)||'unknown')).join(' · ')));
  }
  function sourceLink(entry) {
    const title=text(entry.title) || text(entry.issue) || 'Untitled';
    const url=address(text(entry.url));
    return url?link(title+' ↗',url):el('span',title);
  }
  function row(entry) {
    const li=el('li');
    const status=text(entry.status);
    if(status) li.append(el('span',status,'state '+tone(status)));
    li.append(sourceLink(entry));
    const source=text(entry.source) || text(entry.kind);
    const revision=text(entry.revision);
    const when=date(entry.at || entry.capturedAt);
    const meta=join(text(entry.issue),source,revision && 'Rev '+revision.slice(0,12),when || (!revision?'Date unavailable':''));
    if(meta) li.append(el('small',meta));
    return li;
  }
  function showList(id,entries,empty) {
    const box=$(id);
    const total=box.parentNode.querySelector('.overview-count');
    if (total) total.textContent=entries.length?String(entries.length):'';
    box.replaceChildren(...entries.map(row));
    if(!entries.length) box.append(el('li',empty,'empty'));
  }
  function report(raw) {
    const brief=raw.brief && typeof raw.brief==='object'?raw.brief:{};
    // Poll timestamps alone must not close details or disrupt keyboard focus.
    const signature=JSON.stringify([{...brief,asOf:null},text(raw.projectUrl),raw.proofs]);
    if (signature===reportKey) return;
    reportKey=signature;
    const body=text(brief.text)?brief.text:'';
    $('briefText').textContent=body;
    $('copyBrief').disabled=!body;
    $('fullBrief').hidden=!body;
    const stage=brief.stage || {};
    const context=brief.context || {};
    const label=text(stage.label) || (data.paused?'Paused':'Stage unrecorded');
    const objective=text(context.objective);
    const stageLine=join(objective && label,text(stage.source),date(stage.capturedAt));
    $('briefStage').replaceChildren(el('strong',objective || label));
    if (stageLine) $('briefStage').append(el('small',stageLine));
    if (text(context.successCriteria)) {
      const details=el('details');
      details.append(el('summary','Success criteria'),el('p',text(context.successCriteria)),el('small',date(context.asOf)));
      $('briefStage').append(details);
    }
    if (!body) $('briefStage').append(el('small','No owner brief available for this snapshot.'));
    delivery(brief.delivery || {});
    const proof=brief.proof || {};
    const review=brief.review || {};
    proofSummary(proof,review);
    const owners=list(brief.nextOwnerActions);
    const engineering=list(brief.nextEngineeringActions);
    const actions=owners.length || engineering.length
      ? [['Owner',owners[0]],['Engineering',engineering[0]]]
      : list(brief.nextActions).slice(0,2).map(entry=>['',entry]);
    $('nextActions').replaceChildren(el('h3','Next actions'));
    if (!actions.length) $('nextActions').append(el('p','No next action recorded.'));
    for (const [label,entry] of actions) {
      if(!entry) continue;
      const p=el('p');
      if(label) p.append(el('strong',label+' · '));
      if(text(entry.issue)) p.append(text(entry.issue)+' · ');
      p.append(sourceLink(entry));
      $('nextActions').append(p);
    }
    showList('blockerList',list(brief.blockers),'No blocker evidence supplied.');
    showList('decisionList',list(brief.decisions),'No owner decisions supplied.');
    const proofs=list(proof.receipts || raw.proofs);
    const reviews=list(review.receipts).map(entry=>({...entry,source:'Independent review'}));
    showList('evidenceList',[...proofs,...reviews],'No proof receipts supplied.');
    const nav=$('projectLinks');
    nav.replaceChildren();
    const urls=new Set();
    const links=list(brief.links);
    if (text(raw.projectUrl)) links.push({label:'Project',url:raw.projectUrl});
    for(const entry of [...proofs,...reviews]) {
      const verified=address(text(entry.url));
      if (!verified) continue;
      const url=new URL(verified);
      const pr=url.pathname.match(/^\/[^/]+\/[^/]+\/pull\/(\d+)\/?$/);
      if(url.hostname==='github.com' && pr) links.push({label:'PR #'+pr[1],url:verified});
    }
    for(const entry of links) {
      const href=address(text(entry.url));
      if (!href || urls.has(href) || !text(entry.label)) continue;
      urls.add(href);
      nav.append(link(text(entry.label)+' ↗',href));
      if (urls.size===4) break;
    }
  }
  return function updateOverview(raw) {
    const source=JSON.stringify([mode,data.repo,data.feature]);
    if (sourceKey!==source || mode==='file') {
      sourceKey=source;
      galleryKey=reportKey=currentId=null;
      const isRun=raw.dashboardMode==='run' || (raw.dashboardMode!=='pc' && !data.pc && mode!=='demo');
      view(isRun);
      $('fullBrief').open=false;
    }
    $('views').hidden=false;
    $('viewNote').textContent=!shots.length && raw.dashboardMode==='run'?'No app screenshots supplied.':
      data.pc?data.workers.filter(active).length+' active turns':'';
    gallery(raw);
    report(raw);
  };
})();
