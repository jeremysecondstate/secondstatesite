(() => {
  'use strict';
  const $ = (q, root = document) => root.querySelector(q);
  const all = (q, root = document) => [...root.querySelectorAll(q)];
  const data = JSON.parse($('#book-data').textContent);
  const { internal: I, ledger: L, evidence: E, sources, confirmations, coverage } = data;
  const it = I.totals, lt = L.totals;
  const view = $('#view'), dialog = $('#inspect');
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c =>
    ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
  const usd = new Intl.NumberFormat('en-US', {style:'currency', currency:'USD'});
  const compact = new Intl.NumberFormat('en-US', {notation:'compact', maximumFractionDigits:1});
  const money = n => n == null ? '—' : usd.format(n);
  const pct = n => n == null ? '—' : (n * 100).toFixed(2) + '%';
  const fmtDate = v => {
    if (!v) return '—';
    if (!/^\d{4}-\d\d(-\d\d)?$/.test(v)) return String(v);
    const full = v.length === 10;
    return new Date((full ? v : v + '-01') + 'T12:00:00').toLocaleDateString('en-US',
      {month:'short', year:'numeric', day:full ? 'numeric' : undefined});
  };
  const stamp = v => new Date(v).toLocaleString('en-US', {month:'short',day:'numeric',year:'numeric',
    hour:'numeric',minute:'2-digit',timeZone:'America/Los_Angeles'}) + ' PT';
  const byDate = rows => [...rows].sort((a,b) => (b.date || '').localeCompare(a.date || ''));
  const sum = (rows,key) => rows.reduce((s,r) => s + (r[key] || 0), 0);
  const colors = ['#edbf78','#8cd4c3','#afa1ed','#8faee2','#e29993'];
  const paths = {
    capital:'M3 7l9-4 9 4-9 4z M3 12l9 4 9-4 M3 17l9 4 9-4',
    sales:'M3 7h18v14H3z M8 10V6a4 4 0 0 1 8 0v4',
    profit:'M3 17l7-7 4 4 7-9 M15 5h6v6', payouts:'M3 6h18v14H3z M3 6l14-3v3 M21 11h-6v4h6',
    bank:'M2 8l10-5 10 5z M5 11v7 M12 11v7 M19 11v7 M2 21h20',
    log:'M4 3h16v18H4z M8 8h8 M8 12h8 M8 16h5',
    search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0 M15 15l6 6',
    out:'M6 18L18 6 M7 6h11v11', arrow:'M4 12h16 M14 6l6 6-6 6',
    alert:'M12 3L2 21h20z M12 10v4 M12 17v.1'
  };
  const icon = name => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
  const external = (url,label) => /^https:\/\/(?:drive|docs)\.google\.com\//.test(url || '') ?
    `<a class="out" target="_blank" rel="noopener noreferrer" href="${esc(url)}">${esc(label)} ${icon('out')}</a>` : '';
  let book, page, plotObserver, actions, sectionLinks;
  const go = (key,label) => `<a href="#${book}/${key}" class="out">${esc(label)} ${icon('arrow')}</a>`;
  const action = (fn,label,cls='quiet') => `<button type="button" class="${cls}" data-act="${actions.push(fn)-1}">${label}</button>`;
  const panel = (html,cls='') => `<section class="panel ${cls}">${html}</section>`;
  const heading = (title,sub='',tool='') => `<div class="heading"><div><h2>${esc(title)}</h2>${sub ? `<p class="sub">${esc(sub)}</p>` : ''}</div>${tool}</div>`;
  const pair = (label,n,total=false) => `<div class="pair ${total?'total':''}"><span>${esc(label)}</span><strong>${esc(typeof n==='number'?money(n):n)}</strong></div>`;
  const group = (cls,...parts) => `<div class="${cls}">${parts.join('')}</div>`;
  const note = s => `<p class="note">${esc(s)}</p>`;
  const advice = (...lines) => lines.length ? group('advice',...lines.map(s=>`<div>${esc(s)}</div>`)) : '';
  const kpis = (...items) => group('kpis',...items.map(([id,label,value,hint]) =>
    `<div class="metric"><div class="label">${icon(id)} ${esc(label)}</div><strong>${esc(value)}</strong><small>${esc(hint)}</small></div>`));
  const metric = (title,v,hint,id='capital') => [id,title,money(v),hint];
  const seg = (list,active,fn) => group('seg',...list.map((name,i)=>
    action(()=>fn(i), esc(name),'').replace('type="button"',`type="button" aria-pressed="${i===active}"`)));
  const badge = s => `<span class="pill ${/^(yes|posted|completed|matched|available|complete|reviewed)$/i.test(s)?'ok':/pending|partial|open|review|^no$|unverified|difference/i.test(s)?'warn':''}">${esc(s||'—')}</span>`;
  const currency = r => r.amount == null ? '—' : (r.currency || '') + ' ' + r.amount.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
  const art = r => `<span class="maintext">${esc(r.title || r.id)}</span><small>${esc(r.artist || r.platform)}</small>`;
  const text = (a,b) => `<span class="maintext">${esc(a)}</span><small>${esc(b)}</small>`;
  const dt = (k='date',title='Date') => [k,title,r=>esc(fmtDate(r[k]))];
  const cash = (k,title) => [k,title,r=>money(r[k]),'right'];
  const status = (k='status',title='Status') => [k,title,r=>badge(r[k])];
  const artwork = ['title','Artwork',art,'wrap'];
  const profit = ['profit','Profit',r=>`<span class="${r.profit<0?'down':'up'}">${money(r.profit)}</span>`,'right'];
  const label = s => s.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase()).replace(/\b(Id|Je|Cogs|Url)\b/gi,c=>c.toUpperCase());
  const fields = (obj,keys) => keys.map(field => {
    const [k,title] = field.replace(/^[$%]/,'').split('|');
    const v = obj[k];
    if (v == null || v === '' || typeof v === 'object') return '';
    const val = field.startsWith('$') ? money(v) : field.startsWith('%') ? pct(v) :
      typeof v==='boolean' ? (v?'Yes':'No') : fmtDate(v);
    return `<div class="detail-row"><span>${esc(title||label(k))}</span><strong>${esc(val)}</strong></div>`;
  }).join('');
  function show(title,subtitle,body) {
    $('#detail-label').textContent = subtitle;
    $('#detail').innerHTML = `<h2 id="detail-title">${esc(title)}</h2>${body}`;
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop=0;
  }
  function related(r) {
    if (!r.je && !r.ledger_id) return '';
    const docs = L.receipts.filter(x => (r.je && x.je===r.je) || (r.ledger_id && x.artwork===r.ledger_id));
    if (!docs.length) return '';
    return '<h3>Supporting records</h3>' + docs.map(x=>
      `<div>${external(x.link,x.vendor || x.category) || esc(x.vendor)} · ${esc(x.status)}</div>`).join('');
  }
  const record = (section,title,keys,extra=()=>'',src=book) => r => show(
    r[title] || r.id || section, section+(r.row ? ' · Row '+r.row:''),
    fields(r,keys)+extra(r)+external(sources[src]?.url, 'Open source workbook'));
  function confirmNote(r) {
    const c = confirmations.find(x=>(x.sale && x.sale===r.id) || (x.contribution && x.contribution===r.id));
    return c ? advice(fmtDate(c.date)+' · '+c.note)+external(c.url,'Open supporting document') : '';
  }
  function sale(r) {
    const cycle = I.cycles.find(c=>c.name===r.cycle);
    show(r.title,r.sheet+' · Row '+r.row,fields(r,['artist','date','venue','id'])+confirmNote(r)+
      '<h3>Sale calculation</h3>'+fields(r,['currency','hammer_original|Original hammer','$hammer|Hammer in USD','$commission','$net|Net sale','$basis|Cost basis','$restoration','$profit'])+
      '<h3>Profit allocation</h3>'+note(`${cycle.name} · ${pct(cycle.capital_pool)} capital + ${pct(cycle.worker_pool)} work. Rounded to cents per person.`)+
      cycle.partners.map(p=>pair(p.name+' · '+pct(p.profit_share),r.allocations[p.name])).join('')+
      (r.notes?'<h3>Workbook notes</h3>'+note(r.notes):'')+external(sources.internal.url,'Open SUPREME'));
  }
  function partner(p) {
    show(p.name,'Partner account',fields(p,['$capital|Current capital','%capital_share|Current ownership','$contributions|Logged contributions','$adjustments|Net inventory adjustments','$profit|Allocated profit','$payouts'])+
      I.cycles.map(c=>{
        const row = c.partners.find(x=>x.name===p.name);
        return row ? `<h3>${esc(c.name)}</h3>`+fields(row,['$opening','$contributions','$adjustments','$payouts','$capital','%capital_share','%worker_share|Work share','%profit_share','$profit','$closing']):'';
      }).join('')+external(sources.internal.url,'Open SUPREME'));
  }
  function doc(r) {
    show(r.path.split('/').pop(),r.category, note(r.path)+
      '<h3>Document review</h3>'+note(r.purpose)+fields({...r,value:currency(r)},['kind','date','value|Document amount','method|Read using','pages','duplicate_of'])+
      advice(...r.flags)+(r.restricted ? note('Sensitive original. Link withheld.') : external(r.url,'Open in Drive')));
  }

  // Search and sort the entire register before slicing a page. No row data in URLs.
  function table(id,title,sub,rows,cols,open,filters=[],tool='',preview=false) {
    sectionLinks.push(() => {
      const host = $('#'+id);
      let sort = null, direction = 1, index = 0;
      const pageSize = preview ? rows.length || 1 : 12;
      const filterBox = all('.tools select',host);
      const input = $('.tools input',host);
      const target = $('.table-body',host);
      let visible = [];
      function update() {
        const q = input?.value.trim().toLocaleLowerCase() || '';
        const matches = rows.filter(r=>filterBox.every((f,i)=>!f.value || String(r[filters[i][0]])===f.value)
          && (!q || Object.values(r).some(v=>v!=null && String(v).toLocaleLowerCase().includes(q))));
        if (sort!==null) {
          const key=cols[sort][0];
          matches.sort((a,b)=> a[key]==null ? (b[key]==null?0:1) : b[key]==null ? -1 :
            direction * (typeof a[key]==='number' ? a[key]-b[key] : String(a[key]).localeCompare(String(b[key]),'en',{numeric:true})));
        }
        const n=matches.length, start=index*pageSize;
        visible=matches.slice(start,start+pageSize);
        const head=cols.map(([k,name,,cls],i)=>`<th class="${cls||''}" scope="col" ${i===sort?'aria-sort="'+(direction>0?'ascending':'descending')+'"':''}>${preview?esc(name):`<button data-sort="${i}">${esc(name)}${i===sort?(direction>0?' ↑':' ↓'):''}</button>`}</th>`).join('');
        target.innerHTML=`<div class="tbl"><table aria-label="${esc(title)}"><thead><tr>${head}<th aria-label="Details"></th></tr></thead><tbody>`+
          visible.map((r,i)=>`<tr class="row" data-index="${i}">`+
            cols.map(([k,,render,cls])=>`<td class="${cls||''}">${render?render(r):esc(r[k]??'—')}</td>`).join('')+
            `<td class="right"><button class="openrow" aria-label="Open details for row ${i+1+start}">›</button></td></tr>`).join('')+
          '</tbody></table></div>'+(n?'':'<div class="empty">No records match these filters.</div>')+
          (preview?'':`<div class="pages"><span aria-live="polite">${n?start+1:0}–${start+visible.length} of ${n.toLocaleString()}</span>
          <div class="flex"><button class="page-btn" data-move="-1" ${index?'':'disabled'}>Previous</button><button class="page-btn" data-move="1" ${start+pageSize>=n?'disabled':''}>Next</button></div></div>`);
      }
      host.oninput=()=>{index=0;update();};
      target.onclick=e=>{
        const item=e.target.closest('[data-index],[data-sort],[data-move]');
        if (!item) return;
        if (item.hasAttribute('data-index')) return open(visible[+item.dataset.index]);
        if (item.hasAttribute('data-sort')) {
          const next=+item.dataset.sort;
          direction=sort===next?-direction:1; sort=next; index=0; update();
          $('[data-sort="'+next+'"]',target).focus({preventScroll:true});
        } else {
          index+=+item.dataset.move; update();
          if (host.getBoundingClientRect().top<0) host.scrollIntoView({block:'start'});
        }
      };
      update();
    });
    const controls = preview?'':`<div class="tools"><label class="search">${icon('search')}<input type="search" placeholder="Search ${esc(title.toLowerCase())}" aria-label="Search ${esc(title)}"></label>`+
      filters.map(([k,title])=>`<select aria-label="${esc(title)}"><option value="">${esc(title)}</option>`+
        [...new Set(rows.map(r=>r[k]).filter(Boolean))].sort().map(x=>`<option value="${esc(x)}">${esc(x)}</option>`).join('')+'</select>').join('')+'</div>';
    return `<section id="${id}" class="panel">${heading(title,sub,tool)}${controls}<div class="table-body"></div></section>`;
  }

  let series=0, inventoryIndex=I.inventories.length-1, cycleIndex=I.cycles.length-1;
  function performance() {
    const internal=book==='internal';
    const list=internal?['Profit','Net sales']:['Net income','Sales'];
    const key=internal?(series?'net':'profit'):(series?'sales':'net_income');
    const rows=internal?[...I.sales].sort((a,b)=>(a.date||'').localeCompare(b.date||'')):L.monthly.filter(m=>m.sales||m.expenses||m.other_income||m.cogs);
    let total=0;
    const points=rows.map(r=>{
      total+=r[key];
      return {v:total,delta:r[key],date:fmtDate(r.date||r.month),name:internal?r.title:'Journal month',r};
    });
    function draw() {
      const box=$('.plot');
      const w=box.clientWidth,h=$('svg',box).clientHeight;
      if(!w || !points.length) return;
      const lo=Math.min(0,...points.map(p=>p.v)), hi=Math.max(0,...points.map(p=>p.v));
      const interval=(hi-lo || 1)/4, power=10**Math.floor(Math.log10(interval));
      const step=[1,1.5,2,2.5,3,4,5,6,7.5,8,10].find(n=>n*power>=interval)*power;
      const max=Math.ceil(hi/step)*step, min=Math.floor(lo/step)*step;
      const x=i=>52+(w-66)*i/Math.max(1,points.length-1);
      const y=v=>12+(max-v)/(max-min||1)*(h-45);
      const baseline=y(0);
      const line=points.map((p,i)=>(i?'L':'M')+x(i)+' '+y(p.v)).join(' ');
      let grid='';
      for(let v=min;v<=max+step*.001;v+=step){
        grid+=`<path class="grid" d="M52 ${y(v)}H${w-13}"/><text x="0" y="${y(v)+4}">${v<0?'−':''}$${compact.format(Math.abs(v))}</text>`;
      }
      const stride=Math.ceil(points.length/(w/85));
      const tip=$('.tip',box);
      $('svg',box).setAttribute('viewBox',`0 0 ${w} ${h}`);
      $('svg',box).innerHTML=`<defs><linearGradient id="wash" x2="0" y2="1"><stop stop-color="var(--accent)" stop-opacity=".25"/><stop offset="1" stop-color="var(--accent)" stop-opacity=".015"/></linearGradient></defs>`+
        grid+`<path fill="url(#wash)" d="${line}L${x(points.length-1)} ${baseline}L52 ${baseline}Z"/><path class="line" d="${line}"/>`+
        points.map((p,i)=>{
          const last=i===points.length-1;
          const caption=internal?'Sale '+(i+1):p.date.replace(/ 20(\d\d)/," ’$1");
          const label = last || (i%stride===0 && (points.length-1-i)>=stride*.7);
          return (label?`<text x="${x(i)}" y="${h-6}" text-anchor="${last?'end':!i?'start':'middle'}">${esc(caption)}</text>`:'')+
            `<g tabindex="0" class="point" role="${internal?'button':'img'}" aria-label="${esc(p.name+', '+p.date+', '+money(p.v)+' cumulative')}"><circle class="dot" cx="${x(i)}" cy="${y(p.v)}" r="${last?5:4}"/><circle fill="transparent" cx="${x(i)}" cy="${y(p.v)}" r="12"/></g>`;
        }).join('');
      all('.point',box).forEach((g,i)=>{
        const p=points[i];
        g.onfocus=g.onmouseenter=()=>{
          tip.innerHTML=`<strong>${esc(p.name)}</strong><small>${esc(p.date)}</small>${money(p.delta)} · ${esc(list[series])}<br>${money(p.v)} cumulative`;
          tip.hidden=false;
          tip.style.left=Math.max(0,Math.min(w-tip.offsetWidth,x(i)-tip.offsetWidth/2))+'px';
          tip.style.top=(y(p.v)<h/2?h-tip.offsetHeight-14:0)+'px';
        };
        g.onblur=g.onmouseleave=()=>{tip.hidden=true;};
        if(internal) {
          g.style.cursor='pointer';
          g.onclick=()=>sale(p.r);
          g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();sale(p.r);}};
        }
      });
    }
    sectionLinks.push(()=>{
      plotObserver=new ResizeObserver(draw);
      plotObserver.observe($('.plot'));
    });
    return panel(heading(internal?'Sales performance':'Earnings over time',
      internal?'Cumulative by sale date · '+rows.length+' sales':'Cumulative by active journal month',
      seg(list,series,i=>{series=i;render();}))+
      (points.length?`<div class="plot"><svg role="group" aria-label="${esc(list[series])} chart"></svg><div class="tip" hidden></div></div>`:'<div class="plot empty">No activity yet</div>')+
      `<div class="range"><span><i class="key" style="--key:var(--accent)"></i>${esc(list[series])} · ${money(total)}</span><span>${esc(points[0]?.date)} – ${esc(points.at(-1)?.date)}</span></div>`,'chart');
  }
  function ownership() {
    let offset=0;
    const partners=[...I.partners].sort((a,b)=>b.capital-a.capital);
    const arcs=partners.map((p,i)=>{
      const length=Math.max(0,p.capital_share*100);
      const mark=`<circle cx="55" cy="55" r="48" fill="none" stroke="${colors[i%5]}" stroke-width="10" stroke-linecap="butt" pathLength="100" stroke-dasharray="${Math.max(0,length-0.75)} 100" stroke-dashoffset="${-offset}"/>`;
      offset+=length;
      return mark;
    }).join('');
    return panel(heading('Capital ownership',I.cycles.at(-1).name+' · '+money(it.capital),go('partners','Details'))+
      `<div class="ring"><svg viewBox="0 0 110 110" aria-hidden="true">${arcs}</svg><strong>${partners.length}</strong><small>Partners</small></div>`+
      group('legend',...partners.map((p,i)=>action(()=>partner(p),
        `<i class="key" style="--key:${colors[i%5]}"></i>${esc(p.name)}<span class="percent">${pct(p.capital_share)}</span><span class="amount">${money(p.capital)}</span>`,''))));
  }
  const salesColumns=[artwork,dt(),['cycle','Cycle'],['venue','Venue',null,'wrap'],cash('net','Net sale'),profit];
  function overview() {
    return kpis(metric('Current capital',it.capital,'After recorded payouts'),
      metric('Net sales',it.net,I.sales.length+' sales across '+I.cycles.filter(c=>c.sale_count).length+' cycles','sales'),
      metric('Trading profit',it.profit,it.net?pct(it.profit/it.net)+' of net sales':'After artwork costs','profit'),
      metric('Payouts',it.payouts,I.payouts.length+' recorded · '+money(it.profit-it.payouts)+' retained','payouts'))+
      group('split',performance(),ownership())+
      table('recent','Recent sales','Select a work to see costs and profit by partner.',byDate(I.sales).slice(0,5),salesColumns,sale,[],go('sales','All sales'),true)+
      group('two',panel(heading('Capital roll-forward','All cycles in SUPREME',go('funding','Funding'))+
        pair('Logged contributions',it.contributions)+pair('Net inventory adjustments',it.adjustments)+
        pair('Trading profit',it.profit)+pair('Payouts',-it.payouts)+pair('Current capital',it.capital,true)),
        flags(I.warnings));
  }
  function partners() {
    const c=I.cycles[cycleIndex];
    const select=`<select id="cycle" aria-label="Funding cycle">${I.cycles.map((x,i)=>`<option value="${i}" ${i===cycleIndex?'selected':''}>${esc(x.name)}</option>`).join('')}</select>`;
    sectionLinks.push(()=>{$('#cycle').onchange=e=>{cycleIndex=+e.target.value;render();};});
    return table('allocation','Partner allocations',`${pct(c.capital_pool)} of profit follows capital ownership and ${pct(c.worker_pool)} follows work share.`,c.partners,
      [['name','Partner'],cash('capital','Capital'),...['capital_share','worker_share','profit_share'].map((k,i)=>[k,['Ownership','Work share','Profit share'][i],r=>pct(r[k]),'right']),cash('profit','Profit'),cash('closing','Closing capital')],
      r=>partner(I.partners.find(p=>p.name===r.name)),[],select,true)+
      group('three',...I.partners.map(p=>panel(heading(p.name,'All cycles',action(()=>partner(p),'History '+icon('arrow'),'out'))+
        pair('Contributions',p.contributions)+pair('Inventory adjustments',p.adjustments)+pair('Allocated profit',p.profit)+pair('Payouts',-p.payouts)+pair('Current capital',p.capital,true))))+
      table('history','Funding cycles','Select a cycle to inspect the allocation above.',I.cycles,
        [['name','Cycle'],cash('capital','Capital'),['sale_count','Sales'],cash('net','Net sales'),profit,cash('closing','Closing capital')],
        r=>{cycleIndex=I.cycles.indexOf(r);render();$('#allocation').scrollIntoView();},[], '',true);
  }
  function sales() {
    const rows=byDate(I.sales);
    return kpis(metric('Hammer',it.hammer,'Before commissions','sales'),metric('Commissions',it.commission,'Selling costs','payouts'),
      metric('Net sales',it.net,'Before cost of works'),metric('Trading profit',it.profit,money(it.basis+it.restoration)+' in costs','profit'))+
      table('sales','Sales by work','Open a row for the historical split and the original sale notes.',rows,
        [artwork,dt(),['cycle','Cycle'],['venue','Venue',null,'wrap'],cash('hammer','Hammer'),cash('commission','Fees'),cash('net','Net'),profit],
        sale,[['cycle','All cycles'],['venue','All venues']])+
      confirmations.filter(c=>c.sale).map(c=>advice(c.title+' · '+c.note)).join('');
  }
  function funding() {
    return table('payout','Payouts','Open a payout to see the individual payments. Each distribution is counted once.',byDate(I.payouts),
      [dt(),['sender','From'],['name','Recipient'],cash('amount','Amount'),status()],
      record('Payouts','id',['date','sender','name|Recipient','$amount','status'],r=>
        '<h3>Payment detail</h3>'+r.payments.map(x=>pair(fmtDate(x.date),x.amount)).join('')),[],'',true)+
      table('fund','Contributions','Cash and assigned costs in Capital Log. Inventory adjustments are shown separately under Partners.',byDate(I.contributions),
        [dt(),['name','Partner'],['cycle','Cycle'],['notes','Purpose',null,'wrap'],cash('amount','Amount'),status()],
        record('Capital Log','id',['name','date','cycle','notes','$amount','status'],confirmNote),[['name','All partners'],['cycle','All cycles']])+
      table('subscription','Subscriptions','Invoices and payments may overlap. Undated entries stay unassigned to a month.',byDate(I.subscriptions),
        [['service','Service'],['plan','Plan',null,'wrap'],dt(),cash('paid','Paid'),cash('invoiced','Invoice'),status(),['scope','Scope']],
        record('Subscription log','service',['plan','date','id','$paid','$invoiced','scope','status']),[['service','All services'],['scope','All scopes']]);
  }
  function inventory() {
    const r=I.inventories[inventoryIndex];
    sectionLinks.push(()=>{$('#snapshot').onchange=e=>{inventoryIndex=+e.target.value;render();};});
    return panel(heading('Inventory snapshot','A work can appear in multiple snapshots. Each view preserves its original list.',
      `<select id="snapshot" aria-label="Inventory snapshot">${I.inventories.map((item,i)=>`<option value="${i}" ${i===inventoryIndex?'selected':''}>${esc(item.sheet)}</option>`).join('')}</select>`)+
      group('two',group('',pair('Works in snapshot',String(r.count)),pair('Shipping',r.shipping),pair('Restoration',r.restoration),pair('Snapshot cost',r.cost,true)),
        group('',pair('Works with estimates',String(r.comparable)),pair('Low estimate',r.low),pair('High estimate',r.high),pair('Midpoint',r.midpoint,true))))+
      table('works',r.sheet,'Open a work to see its edition, cost details and associated ledger evidence.',r.items,
        [artwork,['vendor','Source',null,'wrap'],dt('date','Acquired'),cash('cost','Cost'),cash('low','Low'),cash('high','High'),status()],
        record(r.sheet,'title',['artist','medium','year','edition','id','ledger_id','date','vendor','status','location','$cost','$shipping','$restoration','$low','$high','$shipping_difference','$restoration_difference','review'],related),
        [['vendor','All vendors'],['status','All statuses']]);
  }

  function income() {
    return panel(heading('Income statement','SecondState LLC · all posted periods',go('journal','Journal'))+
      pair('Sales revenue',lt.sales)+pair('Cost of goods sold',-lt.cogs)+pair('Gross profit',lt.gross_profit,true)+
      pair('Expenses including commissions',-lt.expenses)+pair('Other income',lt.other_income)+pair('Net income',lt.net_income,true));
  }
  function balance() {
    return panel(heading('Balance sheet','As of '+fmtDate(L.as_of),go('accounts','Accounts'))+
      pair('Assets',lt.assets)+pair('Liabilities',lt.liabilities)+pair('Equity',lt.equity)+
      pair('Bank review clearing¹',lt.clearing)+pair('Balance difference',lt.balance_difference,true)+
      note('¹ Shown separately in the ledger while transactions await classification.'));
  }
  function ledger() {
    return kpis(metric('Book net income',lt.net_income,'Through '+fmtDate(L.as_of),'profit'),
      metric('Gross sales',lt.sales,lt.sales_count+' recorded sales','sales'),
      metric('Book cash',lt.cash,'Through '+fmtDate(L.cash_as_of),'bank'),
      metric('Inventory basis',lt.inventory,lt.inventory_count+' works held'))+
      group('split',performance(),panel(heading('Assets','Recorded balances · USD',go('accounts','Details'))+
        pair('Total assets',lt.assets,true)+
        L.accounts.filter(a=>a.type==='Asset' && a.balance).sort((a,b)=>b.balance-a.balance).map((a,i)=>
          `<div class="pair"><span>${esc(a.name)}</span><strong>${money(a.balance)}</strong></div>
          <div class="roll"><i style="--key:${colors[i%5]};width:${Math.min(100,Math.max(0,a.balance/lt.assets*100))}%"></i></div>`).join('')+
        note('Receivables are ledger balances. Check settlements before treating them as outstanding.')))+
      group('two',income(),balance())+
      group('two',panel(heading('Statement reconciliation','Chase · through '+fmtDate(L.reconciled_month),go('activity','Review'))+
        pair('Open months',String(lt.unreconciled_months))+pair('Bank postings after cash cutoff',String(lt.posted_after_cash))+
        pair('Net change in those postings',lt.posted_after_cash_net)+
        note('Bank activity runs through '+fmtDate(L.activity_as_of)+'. Recorded cash excludes unposted activity.')),flags(L.warnings))+
      note('Figures come from posted journal entries. This working ledger does not determine taxable income.');
  }
  function flags(list) {
    return panel(heading('Review items','Source checks and open questions',go('review','View all'))+
      group('facts',...list.slice(0,3).map(s=>`<div class="flex">${icon('alert')}<span>${esc(s)}</span></div>`))+
      (list.length?'':note('No current exceptions reported.')));
  }
  const je = r=>show(r.id,'Journal Entries · Row '+r.row,
    fields(r,['date','type','description','artwork','reconciled'])+'<h3>Entry lines</h3>'+
    L.journal.filter(x=>x.id===r.id).map(x=>pair(x.account,(x.debit?'Dr '+money(x.debit):'Cr '+money(x.credit)))).join('')+
    related({je:r.id})+external(sources.ledger.url,'Open general ledger'));
  function journal(rows=L.journal) {
    return table('journal','Journal entries',lt.journal_entries.toLocaleString()+' entries · '+lt.journal_lines.toLocaleString()+' lines. Select a line for the complete entry.',rows,
      [dt(),['id','Entry',r=>text(r.id,r.type),'wrap'],['description','Description',null,'wrap'],['account','Account',null,'wrap'],cash('debit','Debit'),cash('credit','Credit')],
      je,[['account','All accounts'],['reconciled','All reconciliation states']]);
  }
  function accounts() {
    return group('two',income(),balance())+table('trial','Trial balance',
      'Debit and credit activity · '+money(lt.debits)+' in debits and '+money(lt.credits)+' in credits.',
      L.accounts,[['code','Code'],['name','Account'],['type','Type'],cash('debit','Debits'),cash('credit','Credits'),cash('ending_debit','Ending Dr'),cash('ending_credit','Ending Cr')],
      record('Chart of Accounts','name',['code','type','normal','$balance','$debit','$credit','$ending_debit','$ending_credit'],
        r=>'<h3>Latest postings</h3>'+L.journal.filter(x=>x.account===r.name).slice(0,5).map(x=>pair(fmtDate(x.date)+' · '+x.id,x.debit?'Dr '+money(x.debit):'Cr '+money(x.credit))).join('')), [['type','All account types']])+
      table('monthly','Monthly results','Active months by journal date',L.monthly.slice().reverse(),
        [dt('month','Month'),cash('sales','Sales'),cash('cogs','COGS'),cash('expenses','Expenses'),cash('other_income','Other income'),cash('net_income','Net income'),cash('cash_change','Cash change')],
        record('Monthly results','month',['$sales','$cogs','$gross_profit','$expenses','$other_income','$net_income','$cash_change']));
  }
  function activity() {
    const rows=L.activity.map(r=>({...r,treatment:r.excluded?'Excluded':'Other',cutoff:r.source==='Chase'&&r.status==='Posted'&&r.date>L.cash_as_of?'After cash cutoff':'Other activity'}));
    return kpis(['bank','Chase posted',String(lt.posted),'Through '+fmtDate(L.activity_as_of)],
      ['log','Active holds',String(lt.pending),lt.superseded+' superseded in archive'],
      metric('After cash cutoff',lt.posted_after_cash_net,lt.posted_after_cash+' Chase postings','profit'),
      ['capital','Matched to sheet',coverage.matched+' / '+coverage.rows,coverage.aliases+' documented alternate IDs'])+
      table('activity','Account activity','Positive amounts are inflows. Transfers between accounts can appear on both sides. Never sum across the feeds.',rows,
        [dt(),['source','Source'],['description','Description',null,'wrap'],status(),cash('amount','Movement'),['review','Review',null,'wrap']],
        r=>record(r.source+' Activity Raw','description',['date','transaction_date','status','$amount|Balance change','$gross','$fee','chase_status','review','bank_review','excluded|Excluded from deductions','je'],related)(r),
        [['source','All accounts'],['status','All statuses'],['cutoff','All dates'],['treatment','All treatments']])+
      group('two',...L.platforms.map(p=>panel(heading(p.source,'Last movement · '+fmtDate(p.as_of))+
        pair('Gifts before fees',p.gifts)+pair('Gift income in journal',p.booked_gifts)+pair('Difference',p.gift_difference,true)+
        pair('Statement fees',p.fees)+pair('Transfers to Chase',p.transfers)+pair('Closing statement balance',p.ending_balance)+
        (p.in_transit_note?note('A subsequent transfer is marked in transit. Verify receipt in Chase.'):'')+
        (p.pending_transfer?note(money(p.pending_transfer)+' pending in Chase.'):'')
      )))+
      table('reconciliation','Statement reconciliation','A blank statement amount indicates an open month.',L.reconciliation,
        [dt('month','Month'),cash('statement','Statement'),cash('adjusted','Adjusted'),cash('ledger','Ledger'),cash('difference','Difference'),status()],
        record('Monthly reconciliation','month',['$statement','$adjusted','$ledger','$difference','status','$posted_net','$activity_difference']))+
      note(`SS TRANSACTIONS was read ${stamp(coverage.checked)}. ${coverage.posted} rows were posted and ${coverage.pending} were marked pending. Linked replacements are excluded from active holds. This check compares the saved sheet to the ledger.`);
  }
  function stock() {
    return table('sold','Sales and cost of goods','The sale date can differ from the reporting period. Both dates are retained.',L.sales,
      [artwork,dt('date','Sale date'),dt('booked_date','Booked'),cash('gross','Gross'),cash('fees','Fees'),cash('basis','Basis'),profit],
      record('Sales & COGS','title',['artwork','id','date','booked_date','platform','$gross','$fees','$net','$basis','$profit','je','cogs_je'],related),[['platform','All venues']])+
      table('stock','Inventory cost basis',lt.inventory_count+' currently held · '+money(lt.inventory)+' book value',L.inventory,
        [artwork,['id','Record'],dt('date','Acquired'),cash('basis','Basis'),status(),dt('sold_date','Sold')],
        record('Inventory Cost Basis','title',['artist','id','date','$basis','status','sold_date','cogs_recorded'],r=>related({ledger_id:r.id})),[['status','All statuses'],['artist','All artists']]);
  }
  function documents() {
    const files=E.files.map(r=>({...r,review:r.flags.length?'Needs review':r.restricted?'Restricted':r.duplicate_of?'Duplicate':r.reviewed?'Reviewed':'Indexed'}));
    return kpis(['log','Documents',String(E.total),E.unique+' distinct files'],
      ['capital','Exact copies',String(E.duplicates),'Matched by content'],
      ['log','Restricted links',String(E.restricted_count),'Sensitive originals'],
      ['sales','For review',String(E.review_count),'See document flags'])+
      table('files','Supporting documents','Select a file to see its purpose and Drive link. Document amounts are in the original currency and may overlap.',files,
        [['path','Document',r=>text(r.path.split('/').pop(),r.kind),'wrap'],['purpose','Purpose',null,'wrap'],dt(),['amount','Amount',r=>esc(currency(r)),'right'],status('review','Review')],
        doc,[['category','All folders'],['review','All reviews'],['currency','All currencies']])+
      (book==='ledger'?table('receipts','Receipt index',lt.receipt_gaps+' marked partial or missing. Storage status follows the ledger. Only verified Drive targets are linked.',L.receipts,
        [dt(),['vendor','Vendor',null,'wrap'],['category','Category',null,'wrap'],cash('amount','USD'),['je','Entry'],status('status','In Drive')],
        record('Receipts Index','vendor',['date','category','$amount','original_amount','artwork','je','status'],r=>external(r.link,'Open supporting record')),
        [['status','All statuses'],['category','All categories']]):'')+
      note('The index excludes repeated bookkeeping runs, backups and saved web assets. A file can support multiple ledger entries. Drive permissions still apply.');
  }
  function review() {
    const isLedger=book==='ledger';
    const issues=isLedger?L.warnings:I.warnings;
    const flagged=E.files.filter(r=>r.flags.length);
    const diff=I.inventories.at(-1).items.filter(r=>r.shipping_difference||r.restoration_difference);
    const compare=it.net-sum(L.sales,'net');
    return group('two',panel(heading('Checks','Current workbook observations')+advice(...issues)+
        (Math.abs(compare)>.005?note('Net sales in SUPREME minus net sales in Sales & COGS equal '+money(compare)+'. Both workbooks retain their own figures.'):'')+
        (isLedger?pair('Trial balance difference',lt.trial_difference)+pair('Unbalanced entries',String(lt.unbalanced_entries)):'')),
      panel(heading('Owner confirmations','Separate from workbook postings')+
        group('facts',...confirmations.map(x=>`<div><h3>${esc(x.title)}</h3><p class="sub">${esc(fmtDate(x.date))} · ${esc(x.note)}</p>${external(x.url,'Open record')}</div>`))))+
      table('flagged','Documents to check','Review the supporting file before assigning a purpose or changing an amount.',flagged,
        [['path','File',r=>esc(r.path.split('/').pop()),'wrap'],['flags','Check',r=>esc(r.flags.join(' · ')),'wrap'],['purpose','Evidence',null,'wrap'],['amount','Amount',r=>esc(currency(r)),'right']],doc)+
      (isLedger?table('spending','Spending review','Recorded comparisons from the general ledger.',L.spending,
        [dt(),['id','Record'],['category','Category'],cash('amount','Amount'),cash('ledger_amount','In ledger'),cash('difference','Difference'),status()],
        record('SUPREME Spending Review','id',['date','category','$amount','$ledger_amount','$difference','status','je'],related),[['status','All statuses']]):
        table('freight','Cost allocations','Differences between recorded costs and the amounts assigned to payers in the latest snapshot.',diff,
          [artwork,cash('shipping','Shipping'),cash('shipping_difference','Difference'),cash('restoration','Restoration'),cash('restoration_difference','Difference')],
          record('Inventory','title',['artist','id','row','$shipping','$shipping_difference','$restoration','$restoration_difference','review'])))+
      panel(heading('Data sources','Snapshot built '+stamp(data.generated*1000))+
        [sources.internal,sources.ledger,sources.transactions].map(s=>`<div class="pair">${external(s.url,s.name)}<small>${s.modified?'Modified '+stamp(s.modified):'Read '+stamp(coverage.checked)}</small></div>`).join('')+
        note('The statement check uses saved records. A refreshed snapshot does not imply a new bank feed.'));
  }
  const maps={
    internal:{overview:['Overview',overview],partners:['Partners',partners],sales:['Sales',sales],inventory:['Inventory',inventory],funding:['Funding & payouts',funding],documents:['Documents',documents],review:['Review',review]},
    ledger:{overview:['Overview',ledger],accounts:['Statements',accounts],journal:['Journal',journal],activity:['Bank activity',activity],stock:['Inventory & sales',stock],documents:['Documents',documents],review:['Review',review]}
  };
  function render() {
    plotObserver?.disconnect();
    actions=[];sectionLinks=[];
    const sections=maps[book];
    const current=k=>k===page?'aria-current="page"':'';
    $('.books').classList.toggle('ledger',book==='ledger');
    all('.switch a').forEach(a=>a.dataset.book===book?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
    $('#asof').textContent='Updated '+stamp(data.generated*1000);
    $('#sections').innerHTML=Object.entries(sections).map(([k,[title]])=>
      `<a href="#${book}/${k}" ${current(k)}>${title}${k==='review'?icon('alert'):''}</a>`).join('');
    const nav=$('#sections'),active=$('[aria-current]',nav);
    nav.scrollLeft=Math.max(0,active.offsetLeft-nav.offsetLeft-nav.clientWidth/2);
    const old=Date.now()-data.generated*1000>36*3600000;
    view.innerHTML=(old?advice('This snapshot is over 36 hours old. Check the latest run before relying on it.'):'')+sections[page][1]();
    sectionLinks.forEach(fn=>fn());
    $('#provenance').innerHTML=`<span>${book==='internal'?'Partner accounts':'SecondState LLC · General accounting'} · USD unless labeled</span><div class="flex">${external(sources[book].url,book==='internal'?'SUPREME':'General Ledger')}${external(sources.folder.url,'The Books')}</div>`;
  }
  function route() {
    dialog.close();
    const [b,p]=location.hash.slice(1).split('/');
    book=b==='ledger'?'ledger':'internal';
    page=Object.hasOwn(maps[book],p)?p:'overview';
    series=0;render();window.scrollTo(0,0);
  }
  view.addEventListener('click',e=>{
    const trigger=e.target.closest('[data-act]');
    if(trigger) actions[trigger.dataset.act]();
  });
  $('.close',dialog).onclick=()=>dialog.close();
  dialog.onclick=e=>{if(e.target===dialog && e.clientX<dialog.getBoundingClientRect().left) dialog.close();};
  window.addEventListener('hashchange',route);
  route();
})();
