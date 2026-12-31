import{Da as h,va as g}from"./E4QIT3R3.js";function w(c,s){if(!s.length)return null;h(c);let t=c.cloneNode(!0);if(!(t instanceof HTMLElement))return null;t.style.transform="none",t.style.transition="none";for(let o of t.querySelectorAll(".selection-overlay, .layout-selection-overlay, .image-selection-overlay, .layout-page-margin-guide"))o.remove();for(let o of t.querySelectorAll("img"))o.loading="eager";let e=t.querySelectorAll(`:scope > .${g.page}`);if(e.length!==s.length)return null;let n=new Map;for(let[o,{size:{w:l,h:u}}]of s.entries()){let f=e.item(o);if(!Number.isFinite(l)||!Number.isFinite(u)||l<=0||u<=0)return null;let d=`${l}px ${u}px`,m=n.get(d)??`folio-sheet-${n.size}`;n.set(d,m),f.style.setProperty("page",m)}let r=Array.from(n,([o,l])=>`@page ${l} { margin: 0; size: ${o}; }`).join(`
`);return{pages:t,css:r}}async function v(c){let s=Array.from(c.querySelectorAll("img"));if(s.length===0)return!0;let t;try{return await Promise.race([Promise.all(s.map(async e=>(typeof e.decode=="function"&&await e.decode(),e.complete&&e.naturalWidth>0))).then(e=>e.every(Boolean)),new Promise(e=>{t=setTimeout(()=>e(!1),15e3)})])}catch{return!1}finally{clearTimeout(t)}}async function A(c,s){let t=w(c,s);if(!t)return!1;let e=c.ownerDocument,n=e.createElement("iframe");n.setAttribute("aria-hidden","true"),n.style.cssText="position:fixed;width:0;height:0;border:0;opacity:0;pointer-events:none",e.body.append(n);let r=n.contentDocument,o=n.contentWindow;if(!r||!o)return n.remove(),!1;let l=!1,u=()=>{clearTimeout(f),n.remove()},f=setTimeout(u,300*1e3);try{for(let a of e.fonts)try{r.fonts.add(a)}catch(i){if(!(typeof i=="object"&&i!==null&&"name"in i&&i.name==="InvalidModificationError"))throw i}let d=Array.from(e.querySelectorAll('style, link[rel="stylesheet"]'),a=>{if(a.disabled||a.sheet?.disabled||a.hasAttribute("disabled"))return Promise.resolve(!0);let i=r.importNode(a,!0);return a.tagName!=="LINK"?(r.head.append(i),Promise.resolve(!0)):new Promise(y=>{i.addEventListener("load",()=>y(!0),{once:!0}),i.addEventListener("error",()=>y(!1),{once:!0}),r.head.append(i)})}),m=r.createElement("style");m.textContent=`
      @page { margin: 0; }
      ${t.css}
      html, body {
        margin: 0;
        background: white;
      }
      * {
        -webkit-print-color-adjust: exact;
        print-color-adjust: exact;
      }
      .paged-editor__pages {
        display: block !important;
        margin: 0 auto !important;
        background: white !important;
      }
      .layout-page {
        break-after: page;
        page-break-after: always;
        border: 0 !important;
        box-shadow: none !important;
        margin: 0 auto !important;
        outline: 0 !important;
      }
      .layout-page:last-child {
        break-after: auto;
        page-break-after: auto;
      }
    `,r.head.append(m),r.body.append(r.importNode(t.pages,!0));let b=async()=>{if(!(await Promise.all(d)).every(Boolean))return!1;r.body.getBoundingClientRect();let[a]=await Promise.all([v(r),r.fonts.ready]);return a},p;try{if(!await Promise.race([b(),new Promise(a=>{p=setTimeout(()=>a(!1),15e3)})])||!n.isConnected)return!1}finally{clearTimeout(p)}return o.addEventListener("afterprint",u,{once:!0}),o.focus(),o.print(),l=!0,!0}finally{l||u()}}export{w as a,v as b,A as c};
