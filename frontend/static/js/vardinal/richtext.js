/* Job descriptions and plan text often arrive as HTML, or as HTML that was escaped on the way in
   (&lt;p&gt;, \u003cp\u003e, \<p>). These helpers turn both into something safe and readable. */
const BLOCK=new Set(['P','DIV','LI','UL','OL','H1','H2','H3','H4','H5','H6','BLOCKQUOTE','TR','SECTION','ARTICLE','HR','PRE']);
const KEEP=new Set(['P','BR','STRONG','B','EM','I','U','UL','OL','LI','H3','H4','BLOCKQUOTE','A','CODE','HR']);
const HEAD={H1:'H3',H2:'H3',H3:'H4',H4:'H4',H5:'H4',H6:'H4'};
const decode=s=>{const t=document.createElement('textarea');t.innerHTML=s;return t.value};
const hasTags=s=>/<\/?[a-z][a-z0-9]*(\s[^<>]*)?>/i.test(s);
const hasEscapedTags=s=>/&lt;\/?[a-z][a-z0-9]*[\s\S]{0,200}?&gt;/i.test(s);

/* Undo escaping layers until real markup (or plain text) is left. */
export function normalise(raw){
  let s=String(raw??'');
  s=s.replace(/\\u003[cC]/g,'<').replace(/\\u003[eE]/g,'>').replace(/\\u0026/g,'&');
  s=s.replace(/\\(?=[<>])/g,'');
  for(let i=0;i<2&&hasEscapedTags(s);i++)s=decode(s);
  s=s.replace(/\\n/g,'\n');
  return s;
}
function paragraphs(text){
  const esc=t=>t.replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  return text.trim().split(/\n{2,}/).map(p=>`<p>${esc(p.trim()).replace(/\n/g,'<br>')}</p>`).join('');
}
/* Sanitised HTML for rich display. Only a small allow-list of tags survives; no attributes except safe links. */
export function safeHtml(raw){
  const s=normalise(raw);
  if(!s.trim())return '';
  if(!hasTags(s))return paragraphs(s);
  const doc=new DOMParser().parseFromString(`<body>${s}</body>`,'text/html');
  const clean=node=>{
    const out=document.createDocumentFragment();
    node.childNodes.forEach(ch=>{
      if(ch.nodeType===3){out.appendChild(document.createTextNode(ch.nodeValue));return}
      if(ch.nodeType!==1)return;
      const tag=ch.tagName;
      if(['SCRIPT','STYLE','IFRAME','OBJECT','EMBED','FORM','INPUT','BUTTON','SVG','NOSCRIPT','TEMPLATE'].includes(tag))return;
      const name=HEAD[tag]||tag;
      if(!KEEP.has(name)){out.appendChild(clean(ch));if(BLOCK.has(tag))out.appendChild(document.createElement('br'));return}
      const el=document.createElement(name.toLowerCase());
      if(name==='A'){const h=ch.getAttribute('href')||'';if(/^(https?:|mailto:)/i.test(h)){el.setAttribute('href',h);el.setAttribute('target','_blank');el.setAttribute('rel','noopener noreferrer')}}
      el.appendChild(clean(ch));out.appendChild(el);
    });
    return out;
  };
  const box=document.createElement('div');box.appendChild(clean(doc.body));
  box.querySelectorAll('p,li,h3,h4,blockquote').forEach(e=>{if(!e.textContent.trim()&&!e.querySelector('br'))e.remove()});
  return box.innerHTML.replace(/(<br>\s*){3,}/g,'<br><br>');
}
/* Plain text for short fields and previews: no tags, no entities, tidy line breaks. */
export function toPlainText(raw){
  const s=normalise(raw);
  if(!hasTags(s))return s.replace(/\s+\n/g,'\n').replace(/[ \t]{2,}/g,' ').trim();
  const doc=new DOMParser().parseFromString(`<body>${s}</body>`,'text/html');
  doc.querySelectorAll('script,style').forEach(e=>e.remove());
  doc.querySelectorAll('br').forEach(e=>e.replaceWith('\n'));
  doc.querySelectorAll('li').forEach(e=>e.prepend('• '));
  doc.querySelectorAll('p,div,li,h1,h2,h3,h4,h5,h6,blockquote,tr').forEach(e=>e.append('\n'));
  return doc.body.textContent.replace(/[ \t]+\n/g,'\n').replace(/\n{3,}/g,'\n\n').replace(/[ \t]{2,}/g,' ').trim();
}
export const excerpt=(raw,n=240)=>{const t=toPlainText(raw).replace(/\s+/g,' ');return t.length>n?t.slice(0,n-1).trimEnd()+'…':t};
/* "insufficient_evidence" -> "Insufficient evidence". Leaves ordinary sentences alone. */
export const humanize=v=>{const t=String(v??'').trim();if(!t)return '';if(/^[a-z0-9]+(_[a-z0-9]+)+$/i.test(t)||/^[a-z0-9]+(-[a-z0-9]+)+$/.test(t)){const s=t.replace(/[_-]+/g,' ').toLowerCase();return s.charAt(0).toUpperCase()+s.slice(1)}if(/^[a-z]+$/.test(t))return t.charAt(0).toUpperCase()+t.slice(1);return t};
