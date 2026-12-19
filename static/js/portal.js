'use strict';
const by=id=>document.getElementById(id);
const role=document.body.dataset.role;
const pendingKey='chincha.pending';
function fail(err){
  by('failure').textContent=err.message || 'No se pudo completar la operación.';
  by('failure').hidden=false;
}
window.addEventListener('unhandledrejection',e=>fail(e.reason));
function keep(text='',destination='chat'){
  try { sessionStorage.setItem(pendingKey,JSON.stringify({text,destination,time:Date.now()})); }
  catch(error){fail(new Error('Habilita el almacenamiento de sesión para conservar tu borrador.'));return false}
  return true;
}
function clearDraft(){try{sessionStorage.removeItem(pendingKey)}catch(error){fail(error)}}
function draft(){
  try{
    const value=JSON.parse(sessionStorage.getItem(pendingKey));
    return value && Date.now()-value.time<1800000?value:null;
  }catch(error){return null}
}
document.querySelector('form[action="/logout"]')?.addEventListener('submit',clearDraft);
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
document.querySelectorAll('[data-info]').forEach(b=>b.onclick=()=>by('info').showModal());
if(by('print'))by('print').onclick=()=>window.print();
const access=by('access');
let registering=false;
function setEye(button,visible){
  const input=by(button.getAttribute('aria-controls'));
  input.type=visible?'text':'password';
  button.setAttribute('aria-pressed',String(visible));
  button.title=(visible?'Ocultar ':'Mostrar ')+(button.id==='reveal'?'contraseña':'confirmación de contraseña');
  button.setAttribute('aria-label',button.title);
}
function resetEyes(){document.querySelectorAll('.eyeButton').forEach(b=>setEye(b,false))}
function mode(reg){
  registering=reg;
  const f=access.elements;
  for(const el of [by('registration'),by('confirmFields')]){el.hidden=!reg;el.disabled=!reg}
  by('accessTitle').textContent=reg?'Crea tu cuenta':'Bienvenido';
  by('accessHelp').textContent=reg?'Tu perfil completará los datos de tus escritos.':'Ingresa para retomar tus consultas y escritos.';
  by('loginTab').setAttribute('aria-pressed',String(!reg));
  by('switch').setAttribute('aria-pressed',String(reg));
  access.action=reg?'/registro':'/login';
  resetEyes();
  access.querySelector('[role=alert]').textContent='';
  access.querySelector('.primary').textContent=reg?'Registrarme':'Ingresar';

}
if(access){
  by('switch').onclick=()=>mode(true);
  by('loginTab').onclick=()=>mode(false);
  document.querySelectorAll('.eyeButton').forEach(button=>button.onclick=()=>setEye(button,button.getAttribute('aria-pressed')!=='true'));
  resetEyes();
  by('auth')?.addEventListener('close',resetEyes);
  window.addEventListener('pagehide',resetEyes);
  access.onsubmit=async event=>{
    event.preventDefault();
    const fields=Object.fromEntries(new FormData(access));
    fields.acepto_privacidad=access.elements.acepto_privacidad.checked;
    const submit=access.querySelector('.primary');
    submit.disabled=true;
    try{
      const r=await api('/api/auth/'+(registering?'registro':'login'),{method:'POST',body:fields});
      if(r.rol!=='ciudadano')clearDraft();
      location.assign(r.redirect);
    }catch(err){access.querySelector('[role=alert]').textContent=err.message}
    finally{submit.disabled=false}
  };
}
const drawer=by('drawer'),search=by('search');
let lastQuestion='';
function enterChat(text){
  if(!text || keep(text))location.assign('/chat');
}
function go(action){
  if(action==='quick'){enterChat('');return}
  if(!['invitado','ciudadano','admin_normativo'].includes(role)){fail(new Error('Este servicio requiere una cuenta ciudadana.'));return}
  const text=by('question')?.value.trim()||lastQuestion||search?.querySelector('input').value||'';
  if(!keep(text,action))return;
  if(['ciudadano','admin_normativo'].includes(role)){location.assign('/ciudadano');return}
  by('pending').textContent=text?'Tu borrador se conservará durante 30 minutos en esta pestaña.':'Ingresa para acceder a tu espacio.';
  mode(false);
  if(by('auth'))by('auth').showModal();else access.elements.email.focus();
}
document.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>go(b.dataset.go));
function loading(node,label){
  const bar=document.createElement('div');
  bar.className='skel';
  bar.setAttribute('role','status');
  bar.textContent=label;
  node.replaceChildren(bar);
}
let sequence=0;
if(drawer){
  by('searchChat').onclick=()=>enterChat(search.querySelector('input').value);
  search.onsubmit=async event=>{
    event.preventDefault();
    const text=search.querySelector('input').value.trim(),box=by('results'),id=++sequence;
    drawer.showModal();
    by('drawerTitle').textContent='Buscar en el corpus';
    by('hint').textContent='La búsqueda no consume cuota. Lleva tu pregunta al chat para consultar a JurisBot.';
    loading(box,'Buscando coincidencias');
    try{
      const response=await api('/api/portal/buscar?q='+encodeURIComponent(text));
      if(id!==sequence)return;
      box.replaceChildren();
      for(const n of response.resultados){
        const article=document.createElement('article');
        article.className='record';
        article.textContent=[n.codigo+' · '+n.titulo,n.entidad,n.extracto].join('\n');
        box.appendChild(article);
      }
      if(!box.children.length)box.textContent='Sin coincidencias vigentes. Prueba otra palabra o consulta en Mesa de Partes.';
    }catch(err){if(id===sequence)box.textContent=err.message}
  };
  document.querySelectorAll('[data-term]').forEach(b=>b.onclick=()=>{search.querySelector('input').value=b.dataset.term;search.requestSubmit()});
  document.querySelectorAll('[data-chattext]').forEach(b=>b.onclick=()=>enterChat(b.dataset.chattext));
}
document.addEventListener('keydown',event=>{
  if(event.key==='/'&&!document.querySelector('dialog[open]')&&!event.target.closest('input,textarea,select,[contenteditable]')){
    event.preventDefault();
    (by('q')||by('question')||search?.querySelector('input'))?.focus();
  }
  if(event.ctrlKey && event.key==='Enter' && event.target===by('question'))by('guestform').requestSubmit();
});

const CSRF = document.querySelector('meta[name=csrf-token]').content;
async function api(url, o = {}) {
  const opt = {method: o.method || 'GET', headers: {'X-CSRF-Token': CSRF}};
  if (o.body) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(o.body); }
  if (o.form) { opt.body = o.form; }
  const r = await fetch(url, opt);
  let data = {};
  try { data = await r.json(); } catch (e) { throw new Error("Respuesta inválida. Actualiza la página e ingresa de nuevo."); }
  if (!r.ok) { const err = new Error(data.mensaje || data.error || ('Error ' + r.status)); err.status = r.status; err.data = data; throw err; }
  return data;
}
function esc(s) { const d = document.createElement('div'); d.textContent = (s === null || s === undefined) ? '' : s; return d.innerHTML; }
function burbuja(cont, clase, texto, extraHtml) {
  const d = document.createElement('div');
  d.className = 'burbuja mb-2 ' + clase;
  if(['b-user','skel'].includes(clase))d.textContent=texto;
  else{
    const heading=document.createElement('strong');
    heading.textContent=({'b-aviso':'Para confirmar','b-error':'Servicio no disponible','b-guide':'Temas disponibles'})[clase]||'JurisBot · Orientación';
    d.append(heading);
    let list=null;
    for(const line of texto.split(/\n|(?=\s+\d+[.)]\s+)/)){
      const value=line.trim();
      if(!value)continue;
      const bullet=value.match(/^(?:[-•*]|\d+[.)])\s+(.+)/);
      const tag=bullet?'li':value.endsWith(':')&&value.length<80?'h6':'p';
      if(bullet&&!list){list=document.createElement('ul');d.append(list)}
      if(!bullet)list=null;
      const node=document.createElement(tag);
      const parts=(bullet?bullet[1]:value).replace(/^#+\s*/,'').split('**');
      parts.forEach((part,i)=>{
        if(i%2){const bold=document.createElement('b');bold.textContent=part;node.append(bold)}
        else node.append(part);
      });
      (list||d).append(node);
    }
  }
  if (extraHtml) { const x = document.createElement('div'); x.className = 'small mt-2'; x.innerHTML = extraHtml; d.appendChild(x); }
  cont.appendChild(d); cont.scrollTop = cont.scrollHeight; return d;
}
function pieNormas(res) {
  let h = '';
  if (res.normas && res.normas.length) h += '<b>Base normativa:</b> ' + res.normas.map(n => {
    const link=n.codigo.startsWith('MPCH-TUPA-')?'https://www.gob.pe/institucion/munichincha/informes-publicaciones/7805778-tupa-2025-municipalidad-provincial-de-chincha':n.codigo==='OM-036-2025-MPCH'?'https://busquedas.elperuano.pe/dispositivo/NL/2487264-1':null;
    return link?'<a target="_blank" rel="noopener" href="'+link+'">'+esc(n.codigo)+' ↗</a>':esc(n.codigo);
  }).join(', ');
  if (res.requiere_mesa_partes && !/mesa de partes/i.test(res.respuesta || '')) h += (h ? '<br>' : '') + 'Para confirmar tu caso, acude a <b>Mesa de Partes</b>.';
  if (res.desde_cache) h += '<br><span class="text-muted">Respuesta en caché</span>';
  return h;
}
function claseRes(estado) { if(['bienvenida','fuera_de_tema'].includes(estado))return 'b-guide';return estado === 'abstencion' ? 'b-aviso' : (estado === 'error_api' ? 'b-error' : 'b-bot'); }


document.querySelectorAll('[data-prompt]').forEach(b=>b.onclick=()=>{
  const field=by('q')||by('question');
  field.value=b.dataset.prompt;field.focus();
});
if(by('guestform')){
  const field=by('question'),log=by('guestlog'),form=by('guestform');
  field.value=draft()?.text||'';clearDraft();
  by('restart').onclick=()=>{log.replaceChildren();field.value='';lastQuestion='';field.focus()};
  form.onsubmit=async e=>{
    e.preventDefault();
    if(form.inert)return;
    const t=field.value.trim();
    if(!t)return;
    log.querySelector('.hello')?.remove();
    lastQuestion=t;field.value='';
    burbuja(log,'b-user',t);
    const wait=burbuja(log,'skel','Revisando tu pregunta');
    form.inert=true;by('restart').disabled=true;
    try{
      const r=await api('/api/invitado/consulta',{method:'POST',body:{pregunta:t}});
      wait.remove();burbuja(log,claseRes(r.estado),r.respuesta,pieNormas(r));
    }catch(err){
      wait.remove();burbuja(log,err.status===429?'b-aviso':'b-error',err.data?.respuesta||err.message);
    }finally{form.inert=false;by('restart').disabled=false;field.focus()}
  };
}
function showSpace(name){
  document.querySelectorAll('[data-personal]').forEach(a=>{
    const active=a.dataset.personal===name;
    a.classList.toggle('active',active);
    if(active)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
  });
  const inChat=name==='consulta';
  by(inChat?'sideHistory':'homeHistory').append(by('historyPanel'));
  document.querySelectorAll('[data-space]').forEach(el=>el.hidden=el.dataset.space!==name);
  by('backhome').hidden=name==='inicio';
  by('paper').hidden=name!=='editor';
  document.body.classList.toggle('proofing',name==='editor');
  document.body.classList.toggle('document-editor',name==='editor');
  if(name==='editor')requestAnimationFrame(()=>window.fitDocumentPreview?.());
  if(location.hash!==('#'+name))history.replaceState(null,'','#'+name);
  if(inChat)by('chat').scrollTop=by('chat').scrollHeight;
  window.scrollTo(0,0);
}
if(by("chat")){
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>showSpace(b.dataset.view));
const personalLinks=document.querySelectorAll('[data-personal]');
personalLinks.forEach(a=>a.onclick=e=>{e.preventDefault();showSpace(a.dataset.personal)});
function openSection(){
  const key=location.hash.slice(1);
  showSpace(['consulta','escritos','editor','perfil'].includes(key)?key:'inicio');
}
window.addEventListener('hashchange',openSection);
openSection();
const formLetter=by('letter'),fields=formLetter.elements;
fields.fecha.defaultValue=new Date().toLocaleDateString('sv-SE',{timeZone:'America/Lima'});
let cases=[],changed=false,templateDirty=false;
const textFields=['asunto','hechos','derecho','pedido'];
const templateStatus=by('templateStatus'),caseHint=by('caseHint'),variant=by('documentVariant');
let selectedType=fields.tipo.value,selectedVariant='';
function renderLetter(){
  const values=Object.fromEntries(new FormData(formLetter));
  const paper=by('paper'),design=by('documentDesign').value;
  paper.dataset.design=design;
  paper.innerHTML=window.JurisDocumentos.render(values,design);
  paper.hidden=false;
  window.fitDocumentPreview();
}
window.fitDocumentPreview=()=>{
  const paper=by('paper');
  if(paper.hidden||!paper.parentElement.clientWidth)return;
  paper.style.zoom=String(Math.min(1,paper.parentElement.clientWidth/794));
};
window.addEventListener('resize',window.fitDocumentPreview);
window.addEventListener('afterprint',window.fitDocumentPreview);
function setVariants(type,selected=''){
  const definition=window.JurisDocumentos.templates[type];
  variant.replaceChildren();
  for(const item of definition.variants){
    const option=document.createElement('option');
    option.value=item.value;option.textContent=item.label;
    option.selected=item.value===selected;
    variant.append(option);
  }
  return definition.variants.find(item=>item.value===selected)||definition.variants[0];
}
function applyTemplate(type,variantValue,confirmReplace=true){
  if(confirmReplace&&templateDirty&&!confirm('Cambiar la plantilla reemplazará los textos editados. ¿Deseas continuar?'))return false;
  const draft=setVariants(type,variantValue);
  fields.tipo.value=type;
  variant.value=draft.value;
  fields.asunto.value=draft.asunto;
  fields.hechos.value=draft.hechos;
  fields.derecho.value=draft.derecho;
  fields.pedido.value=draft.pedido;
  selectedType=type;selectedVariant=draft.value;templateDirty=false;
  caseHint.textContent='Hechos breves sugeridos: '+draft.suggestion;
  templateStatus.textContent='Plantilla cargada. Puedes editarla; cambiar de tipo o variante reemplazará estos textos.';
  by('docError').textContent='';
  renderLetter();
  return true;
}
formLetter.addEventListener('input',event=>{
  changed=true;
  if(textFields.includes(event.target.name))templateDirty=true;
  renderLetter();
});
formLetter.addEventListener('reset',()=>{
  changed=false;templateDirty=false;caseHint.textContent='';
  templateStatus.textContent='Formulario limpio.';
  by('docError').textContent='';
  setTimeout(()=>{
    if(changed)return;
    selectedType=fields.tipo.value;
    const first=window.JurisDocumentos.templates[selectedType].variants[0];
    setVariants(selectedType,first.value);
    selectedVariant=first.value;
    renderLetter();
  },0);
});
fields.tipo.addEventListener('change',()=>{
  const type=fields.tipo.value;
  if(!applyTemplate(type,window.JurisDocumentos.templates[type].variants[0].value)){
    fields.tipo.value=selectedType;variant.value=selectedVariant;
  }
});
variant.addEventListener('change',()=>{
  if(!applyTemplate(selectedType,variant.value)){
    variant.value=selectedVariant;
  }
});
by('restoreText').onclick=()=>applyTemplate(selectedType,selectedVariant);
by('documentDesign').addEventListener('change',()=>{
  renderLetter();
  try{localStorage.setItem('jurisbot.document.design',by('documentDesign').value)}
  catch(error){by('previewStatus').textContent='No se pudo guardar el diseño en este navegador.'}
});
try{
  const savedDesign=localStorage.getItem('jurisbot.document.design');
  if(savedDesign&&Array.from(by('documentDesign').options).some(option=>option.value===savedDesign)){
    by('documentDesign').value=savedDesign;
  }
}catch(error){by('previewStatus').textContent='No se pudo leer el diseño guardado en este navegador.'}
by('cleanPrint').addEventListener('change',()=>document.body.classList.toggle('print-clean',by('cleanPrint').checked));
function documentData(){
  const entries=new FormData(formLetter),data=Object.fromEntries(entries);
  data.comunes=entries.getAll('comunes');
  return data;
}
function compose(e){
  if(e){
    if(changed&&!confirm('¿Reemplazar el borrador actual con los datos del expediente?'))return;
    formLetter.reset();
    fields.eid.value=e.id;
    applyTemplate('Escrito de Descargo de Multa','primerizo',false);
    fields.ref.value='Expediente #'+e.id+' · CUIS '+(e.codigo_cuis||'por verificar');
    fields.asunto.value='Formulo descargo contra la Papeleta/Resolución N.° '+(e.codigo_cuis||'[N.° de expediente]');
    fields.hechos.value+='\n\nDatos del expediente:\n'+['Documento: '+(e.tipo_documento||'por verificar'),e.fecha_notificacion?'Notificación: '+e.fecha_notificacion:'',e.monto!=null?'Monto: S/ '+e.monto:'',...(e.inconsistencias||[])].filter(Boolean).join('\n');
    if(e.fecha_limite)by('caseHint').textContent='Plazo orientativo: '+e.fecha_limite+'. Confírmalo antes de presentar.';fields.pedido.value='Solicito que se revisen los hechos y documentos indicados en este escrito.';
    changed=true;templateDirty=false;renderLetter();
  }
  showSpace('editor');
}
by('profileForm').onsubmit=async ev=>{
  ev.preventDefault();
  const status=by('profileStatus');
  try{
    const result=await api('/api/ciudadano/perfil',{method:'POST',body:Object.fromEntries(new FormData(ev.target))});
    for(const [key,value] of Object.entries(result)){
      const input=fields[key],wasDefault=input.value===input.defaultValue;
      if(input.tagName==='SELECT'){
        for(const option of input.options)option.defaultSelected=option.value===value;
        input.value=value;
      }else{input.defaultValue=value;if(wasDefault||!changed)input.value=value}
    }
    by('profileName').textContent=result.nombre;
    by('greeting').textContent=result.nombre.split(' ')[0];
    document.querySelector('.identity').textContent=result.nombre[0].toUpperCase()+' · Mi perfil';
    status.textContent='Perfil actualizado. Revisa los datos al preparar tu escrito.';
  }catch(error){status.textContent=error.message}
};
formLetter.onsubmit=event=>{
  event.preventDefault();
  renderLetter();
  by('previewStatus').textContent='La vista previa se actualiza al editar los campos.';
  by('paper').scrollIntoView({behavior:'smooth',block:'start'});
};
by('printLetter').onclick=()=>window.print();
by('copyLetter').onclick=async()=>{
  try{
    const text=by('paper').innerText.trim();
    if(!text)throw new Error('No hay texto para copiar.');
    if(navigator.clipboard&&window.isSecureContext)await navigator.clipboard.writeText(text);
    else{
      const field=document.createElement('textarea');
      field.value=text;field.setAttribute('readonly','');
      field.style.position='fixed';field.style.opacity='0';
      document.body.append(field);field.select();
      const copied=document.execCommand('copy');field.remove();
      if(!copied)throw new Error('El navegador no permitió copiar. Selecciona el texto de la vista previa.');
    }
    by('previewStatus').textContent='Texto del escrito copiado al portapapeles.';
  }catch(error){by('previewStatus').textContent=error.message}
};
by('saveWord').onclick=async()=>{
  const button=by('saveWord');button.disabled=true;
  try{
    const response=await fetch('/api/ciudadano/escrito.docx',{method:'POST',headers:{'X-CSRF-Token':CSRF,'Content-Type':'application/json'},body:JSON.stringify(documentData())});
    if(!response.ok||response.redirected){
      let message='No se pudo generar Word. Revisa los campos obligatorios y tu sesión.';
      try{const result=await response.json();message=result.mensaje||result.error||message}catch(error){}
      throw new Error(message);
    }
    const a=document.createElement('a');a.href=URL.createObjectURL(await response.blob());a.download='Escrito-Chincha.docx';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
    by('previewStatus').textContent='Documento Word descargado.';
  }catch(error){by('previewStatus').textContent=error.message}
  finally{button.disabled=false}
};
applyTemplate(selectedType,window.JurisDocumentos.templates[selectedType].variants[0].value,false);
renderLetter();
by('fresh').onclick=()=>{showSpace('consulta');by('nuevo').click();by('q').focus()};
by('fromChat').onclick=()=>compose(cases.find(e=>e.id===expId));
by('findChat').oninput=()=>{
  const term=by('findChat').value.toLowerCase().trim();
  let count=0;
  by('convs').querySelectorAll('a').forEach(a=>{a.hidden=!a.textContent.toLowerCase().includes(term);if(!a.hidden)count++});
  by('historyNote').textContent=count+(count===1?' conversación visible':' conversaciones visibles')+' · Solo de tu cuenta';
};
async function dates(){
  const rows=await api('/api/ciudadano/plazos');
  const box=by('dates');box.replaceChildren();
  const next=rows.filter(x=>x.dias_restantes>=0).slice(0,3);
  if(!next.length)box.textContent='Sin plazos próximos registrados.';
  for(const e of next){
    const line=document.createElement('p');line.className='deadline';line.textContent='#'+e.id+' · '+e.fecha_limite+' · '+e.dias_restantes+' días restantes (orientativo)';box.append(line);
  }
}
dates().catch(fail);
let convId = null, expId = null, CV = by('ctx-cv').textContent;
const TITULOS = {};
const chat = document.getElementById('chat');
function pintarHilo() {
  const t = TITULOS[convId];
  document.getElementById('ctx-hilo').textContent = convId ? ('Hilo #' + convId + (t ? ' · ' + t.slice(0, 32) : '')) : (expId ? 'Nuevo hilo · expediente #' + expId : 'Nuevo hilo');
}
function actualizarCV(nuevo) {
  if (!nuevo) return;
  const chip = document.getElementById('ctx-cv'); const cambio = nuevo !== CV;
  chip.textContent = nuevo; CV = nuevo;
  chip.parentElement.classList.toggle('alerta', cambio);
  chip.parentElement.title = cambio ? 'La normativa vigente se actualizó durante esta conversación' : 'Versión del corpus normativo vigente';
}
function pintarMsg(m) {
  if (m.rol === 'usuario') burbuja(chat, 'b-user', m.contenido);
  else burbuja(chat, claseRes(m.estado_respuesta), m.contenido, pieNormas({normas: m.normas}));
}
function setCtx(id) {
  expId = id; const c = document.getElementById('ctx');
  if (id) { c.textContent = 'Conversación vinculada al expediente #' + id + ' (CUIS, monto e inconsistencias como contexto).'; c.classList.remove('d-none'); }
  else c.classList.add('d-none');
  pintarHilo();
}
async function cargarConvs() {
  const l = await api('/api/ciudadano/conversaciones'); const box = document.getElementById('convs'); box.innerHTML = '';
  l.forEach(c => { TITULOS[c.id] = c.titulo; const a = document.createElement('a'); a.href = '#'; a.className = 'list-group-item list-group-item-action' + (c.id === convId ? ' active' : ''); a.textContent = c.titulo;const date=document.createElement('small');date.textContent=c.actualizado_en.slice(0,10);a.append(date);
    a.onclick = (e) => { e.preventDefault(); abrir(c.id); }; box.appendChild(a); });
  by('findChat').oninput();if(!l.length)box.textContent='Tus conversaciones aparecerán aquí cuando hagas una consulta municipal.';
  pintarHilo();
}
async function abrir(id) {
  const c = await api('/api/ciudadano/conversaciones/' + id); convId = c.id; TITULOS[c.id] = c.titulo; chat.innerHTML = '';
  showSpace('consulta');c.mensajes.forEach(pintarMsg); setCtx(c.expediente_id); cargarConvs();
}
document.getElementById('nuevo').onclick = () => { convId = null; chat.innerHTML = ''; setCtx(null); cargarConvs(); };
function pintarCuotas(c) {
  by('daily').replaceChildren();by('cuotas').replaceChildren();
  for(const [kind,title] of [['consultas','Consultas'],['ocr','Documentos']]){
    const {usadas,limite}=c[kind];
    const label=document.createElement('label'),bar=document.createElement('progress');
    bar.max=Math.max(limite,1);bar.value=usadas;
    label.textContent=title+' · '+usadas+' de '+limite+' usados';
    label.append(bar);by('cuotas').append(label);by('daily').append(label.cloneNode(true));
  }
}
document.getElementById('f').addEventListener('submit', async (e) => {
  e.preventDefault(); const q = document.getElementById('q'), btn = document.getElementById('btn');
  const t = q.value.trim(); if (!t) return;
  burbuja(chat, 'b-user', t); q.value = ''; btn.disabled = true;
  for(const id of ['nuevo','fresh','convs','exps'])by(id).inert=true;
  const espera = burbuja(chat, 'skel', 'Consultando normas vigentes');
  try {
    const r = await api('/api/ciudadano/consulta', {method: 'POST', body: {pregunta: t, conversacion_id: convId, expediente_id: convId ? null : expId}});
    convId = r.conversacion_id ?? convId; espera.remove(); burbuja(chat, claseRes(r.estado), r.respuesta, pieNormas(r)); pintarCuotas(r.cuotas); actualizarCV(r.corpus_version); cargarConvs();
  } catch (err) { espera.remove(); burbuja(chat, err.status === 429 ? 'b-aviso' : 'b-error', (err.data && err.data.respuesta) || err.message); }
  finally { for(const id of ['nuevo','fresh','convs','exps'])by(id).inert=false; btn.disabled = false; if(!by('q').closest('[data-space]').hidden)q.focus(); }
});
function htmlExp(e) {
  const inc = (e.inconsistencias || []).map(i => '<li>' + esc(i) + '</li>').join('');
  const plazo = e.fecha_limite ? ('Fecha límite orientativa: <b>' + esc(e.fecha_limite) + '</b> (' + (e.dias_restantes >= 0 ? e.dias_restantes + ' días' : 'vencida') + ')') : 'Plazo no calculado (fecha de notificación no legible)';
  return '<div class="border rounded p-2 mb-2"><b>#' + e.id + ' ' + esc(e.tipo_documento) + '</b><br><code>CUIS: ' + esc(e.codigo_cuis || '—') + '</code> · Monto: ' + (e.monto !== null ? 'S/ ' + e.monto.toFixed(2) : '—') + '<br><span class="deadline">' + plazo + '</span>' +
    (inc ? '<ul class="mb-1 ps-3">' + inc + '</ul>' : '') + '<div class="d-flex flex-wrap gap-1 mt-1"><button class="btn btn-sm btn-outline-primary" data-chat="' + e.id + '">Preguntar</button>' +
    '<button class="btn btn-sm btn-outline-secondary" data-compose="'+e.id+'">Preparar escrito</button></div></div>';
}
async function cargarExps() {
  const l = await api('/api/ciudadano/expedientes'); const box = document.getElementById('exps');
  cases=l;
  by('expcount').textContent=l.length+' expedientes visibles';
  box.innerHTML = l.length ? l.map(htmlExp).join('') : '<span class="text-muted">Aún no tienes expedientes.</span>';
  box.querySelectorAll('[data-compose]').forEach(b=>b.onclick=()=>compose(l.find(e=>e.id===Number(b.dataset.compose))));
  box.querySelectorAll('[data-chat]').forEach(b => b.onclick = () => { convId = null; chat.innerHTML = ''; showSpace('consulta');setCtx(parseInt(b.dataset.chat)); document.getElementById('q').focus(); });
}
async function analizarDocumento(archivo) {
  const bo = document.getElementById('bo'), d = document.getElementById('diag');
  const fd = new FormData(); fd.append('imagen', archivo, archivo.name || 'documento.jpg');
  bo.disabled = true; loading(d,'Analizando documento');
  try {
    const r = await api('/api/ciudadano/ocr', {method: 'POST', form: fd});
    d.innerHTML = '<div class="alert alert-success p-2">Diagnóstico guardado como expediente #' + r.expediente.id + '.</div>';
    pintarCuotas(r.cuotas); document.getElementById('fo').reset(); cargarExps();dates(); return true;
  } catch (err) { d.innerHTML = '<div class="alert alert-danger p-2">' + esc(err.message) + '</div>'; return false; }
  finally {photoBusy=false;setPhotoControls()}
}
const photoForm=by('fo'),preview=by('photoPreview'),statusPhoto=by('photoStatus');
let photo=null,photoURL='',photoBusy=false;
function setPhotoControls(){
  by('bo').disabled=photoBusy||!photo;
  for(const id of ['takePhoto','pickPhoto','removePhoto'])by(id).disabled=photoBusy;
}
function clearPhoto(){
  photo=null;
  by('photoDialog').close();
  by('fullPhoto').removeAttribute('src');
  preview.removeAttribute('src');
  by('photoBox').hidden=true;
  if(photoURL)URL.revokeObjectURL(photoURL);
  photoURL='';
  statusPhoto.textContent='';
  by('camera').value=by('img').value='';
  setPhotoControls();
}
function choosePhoto(file){
  if(!file||photoBusy)return;
  clearPhoto();by('diag').replaceChildren();
  if(!['image/jpeg','image/png','image/webp'].includes(file.type)||!file.size||file.size>Number(photoForm.dataset.limit)*1048576){
    statusPhoto.textContent='Selecciona una imagen válida dentro del límite indicado.';return;
  }
  const url=URL.createObjectURL(file);photoURL=url;
  const check=new Image();
  check.onload=()=>{
    if(url!==photoURL)return;
    photo=file;
    preview.src=url;by('photoBox').hidden=false;
    statusPhoto.textContent=file.name+' · '+check.naturalWidth+' × '+check.naturalHeight+' px';
    setPhotoControls();
  };
  check.onerror=()=>{if(url===photoURL){clearPhoto();statusPhoto.textContent='No se pudo leer esta imagen. Prueba con otra foto.'}};
  check.src=url;
}
by('takePhoto').onclick=()=>by('camera').click();
by('pickPhoto').onclick=()=>by('img').click();
for(const id of ['img','camera'])by(id).onchange=e=>choosePhoto(e.target.files[0]);
by('zoomPhoto').onclick=by('expandPhoto').onclick=()=>{
  if(!photo)return;
  by('fullPhoto').src=photoURL;
  by('photoDialog').showModal();
};
by('removePhoto').onclick=()=>photoForm.reset();
photoForm.onreset=clearPhoto;
window.addEventListener('pagehide',clearPhoto);
photoForm.onsubmit=e=>{
  e.preventDefault();
  if(!photo||photoBusy)return;
  photoBusy=true;setPhotoControls();analizarDocumento(photo);
};

function avisoPend(txt) { const a = document.getElementById('pend-aviso'); a.textContent = txt; a.classList.remove('d-none'); }

function resume(){
  const p=draft();
  clearDraft();
  if(!p)return;
  if(p.text && !['ocr','draft'].includes(p.destination)){
    showSpace('consulta');by('q').value=p.text.slice(0,800);
    avisoPend('Recuperamos tu borrador. Revísalo antes de enviarlo.');
    by('q').focus();
  }else if(['ocr','draft'].includes(p.destination)){
    showSpace(p.destination==='draft'?'editor':'escritos');
  }
}
Promise.all([api('/api/ciudadano/cuotas').then(pintarCuotas),cargarConvs(),cargarExps()]).then(pintarHilo).catch(fail).finally(resume);

}

if(by("kpis")){

(async () => {
  const d = await api('/api/b2g');
  const k = [['Consultas', d.total], ['Tasa de abstención', d.tasa_abstencion + '%'], ['Errores de API', d.errores_api], ['Desde caché', d.desde_cache], ['Latencia prom.', d.latencia_prom_ms + ' ms']];
  document.getElementById('kpis').innerHTML = k.map(x => '<div class="col-6 col-md"><div class="card shadow-sm text-center"><div class="card-body py-2"><div class="fs-4 fw-bold">' + esc(x[1]) + '</div><div class="small text-muted">' + x[0] + '</div></div></div></div>').join('');
  document.getElementById('alertas').innerHTML = d.alertas.map(a => '<div class="alert alert-warning py-2 mb-2">' + esc(a) + '</div>').join('') || '<div class="alert alert-success py-2">Sin alertas de simplificación por ahora.</div>';
  document.getElementById('abst').innerHTML = d.abstenciones_recientes.map(a => '<li>' + esc(a.pregunta_anonima) + ' <span class="text-muted">(' + esc(a.fecha.slice(0, 10)) + ')</span></li>').join('') || '<li class="text-muted">Sin registros.</li>';
  if(!d.total)by('c2').replaceWith('Todavía no se han registrado consultas.');
  if(!d.top_normas.length)by('c3').replaceWith('Sin citas normativas en este periodo.');
  if(!window.Chart) throw new Error('Chart.js no está disponible. Comprueba la conexión para ver gráficos.');
  if(matchMedia('(prefers-reduced-motion: reduce)').matches)Chart.defaults.animation=false;
  Chart.defaults.font.family='Inter, Arial';
  Chart.defaults.color='#425a70';
  Chart.defaults.borderColor='#e5edf1';
  Chart.defaults.plugins.legend.labels.usePointStyle=true;
  Chart.defaults.plugins.legend.labels.pointStyle='circle';
  Chart.defaults.plugins.legend.labels.boxHeight=7;
  if(Chart.defaults.animation)Chart.defaults.animation.duration=380;
  new Chart(document.getElementById('c1'), {type: 'line', options:{scales:{y:{min:0,ticks:{precision:0}}}}, data: {labels: d.serie.map(s => s.fecha.slice(5)), datasets: [
    {label: 'Consultas', data: d.serie.map(s => s.consultas), borderColor: '#205aa0', tension: .3},
    {label: 'Abstenciones', data: d.serie.map(s => s.abstenciones), borderColor: '#be542d', tension: .3}]}});
  if(d.total)new Chart(document.getElementById('c2'), {type: 'doughnut', data: {labels: ['Con respaldo', 'Abstención', 'Error API'], datasets: [{data: [d.estados.ok, d.estados.abstencion, d.estados.error_api], backgroundColor: ['#087464', '#be542d', '#526373']}]}});
  if(d.top_normas.length)new Chart(document.getElementById('c3'), {type: 'bar', data: {labels: d.top_normas.map(n => n.codigo), datasets: [{label: 'Consultas', data: d.top_normas.map(n => n.consultas), backgroundColor: '#205aa0'}]}, options: {indexAxis: 'y'}});
})().catch(e=>{by('kpis').querySelector('.skel')?.remove();fail(e)});
}

if(by("tabs")){

if(by('refresh'))by('refresh').onclick=()=>location.reload();
const $ = (id) => document.getElementById(id);
const layout=$('adminlayout'),toggle=$('hamburger');
const footer=document.querySelector('footer.wrap');
if(footer)by('admincontent').append(footer);
const sizeKey=matchMedia('(max-width:740px)').matches?'jb.sidebar.mobile':'jb.sidebar.desktop';
function setCompact(compact){
  layout.classList.toggle('compact',compact);
  toggle.setAttribute('aria-expanded',String(!compact));
  toggle.title=compact?'Ampliar menú':'Contraer menú';
  toggle.setAttribute('aria-label',toggle.title);
  requestAnimationFrame(()=>window.dispatchEvent(new Event('resize')));
}
let compact=sizeKey.endsWith('mobile');
try{compact=(localStorage.getItem(sizeKey)??String(compact))==='true'}catch(error){console.warn('Preferencia temporal')}
setCompact(compact);
toggle.onclick=()=>{
  compact=!layout.classList.contains('compact');
  setCompact(compact);
  try{localStorage.setItem(sizeKey,String(compact))}catch(error){console.warn('Preferencia temporal')}
};
if(by('tb-n')){
document.querySelectorAll('#tabs [data-t]').forEach(a => a.onclick = (e) => {
  e.preventDefault();window.scrollTo(0,0);$('adminTitle').textContent=a.textContent;document.querySelectorAll('#tabs .nav-link').forEach(x=>{x.classList.remove('active');x.removeAttribute('aria-current')});
  a.classList.add('active');a.setAttribute('aria-current','page');
  history.replaceState(null,'','#'+a.dataset.t);
  document.querySelectorAll('.pane').forEach(p => p.classList.add('d-none')); $(a.dataset.t).classList.remove('d-none');
  ({'overview':()=>window.dispatchEvent(new Event('resize')),'t-norm': cargarN, 't-usr': cargarU, 't-aud': cargarA, 't-ev': cargarE})[a.dataset.t]();
});
let NORMAS = [];
async function cargarN() {
  const d = await api('/api/admin/normativas'); NORMAS = d.normativas; $('cv').textContent = d.corpus_version;
  $('tb-n').innerHTML = '';
  NORMAS.forEach(n => {
    const tr = document.createElement('tr');
    tr.innerHTML = '<td><code>' + esc(n.codigo) + '</code></td><td>' + esc(n.titulo) + '</td><td>' + esc(n.categoria) + '</td><td><span class="badge bg-' + (n.estado === 'vigente' ? 'success' : 'secondary') + '">' + n.estado + '</span></td><td class="small">' + esc(n.actualizado_por || '') + '<br>' + esc(n.actualizado_en) + '</td><td class="text-nowrap"></td>';
    const td = tr.lastElementChild;
    const mk = (t, c, f) => { const b = document.createElement('button'); b.className = 'btn btn-sm btn-outline-' + c + ' me-1'; b.textContent = t; b.onclick = f; td.appendChild(b); };
    mk('Editar', 'primary', () => editar(n));
    mk(n.estado === 'vigente' ? 'Derogar' : 'Reactivar', 'warning', async () => { await api('/api/admin/normativas/' + n.id, {method: 'PUT', body: {estado: n.estado === 'vigente' ? 'derogada' : 'vigente'}}); cargarN(); });
    mk('Eliminar', 'danger', async () => { if (confirm('¿Eliminar ' + n.codigo + ' definitivamente?')) { await api('/api/admin/normativas/' + n.id, {method: 'DELETE'}); cargarN(); } });
    $('tb-n').appendChild(tr);
  });
}
function editar(n) {
  $('form-n').classList.remove('d-none');
  $('n-id').value = n ? n.id : ''; $('n-codigo').value = n ? n.codigo : ''; $('n-titulo').value = n ? n.titulo : ''; $('n-cat').value = n ? n.categoria : 'TUPA';
  $('n-estado').value = n ? n.estado : 'vigente'; $('n-entidad').value = n ? n.entidad : 'Municipalidad Provincial de Chincha'; $('n-texto').value = n ? n.texto : '';
}
$('nueva').onclick = () => editar(null);
$('n-cancelar').onclick = () => $('form-n').classList.add('d-none');
$('n-guardar').onclick = async () => {
  const body = {codigo: $('n-codigo').value, titulo: $('n-titulo').value, categoria: $('n-cat').value, estado: $('n-estado').value, entidad: $('n-entidad').value, texto: $('n-texto').value};
  try { const id = $('n-id').value; await api(id ? '/api/admin/normativas/' + id : '/api/admin/normativas', {method: id ? 'PUT' : 'POST', body}); $('form-n').classList.add('d-none'); cargarN(); }
  catch (e) { alert(e.message); }
};
async function cargarU() {
  const d = await api('/api/admin/usuarios'); $('defcuotas').textContent = d.defecto.consultas + ' consultas / ' + d.defecto.ocr + ' OCR por día'; $('tb-u').innerHTML = '';
  d.usuarios.forEach(u => {
    const tr = document.createElement('tr'); const ciud = u.rol === 'ciudadano';
    tr.innerHTML = '<td>' + esc(u.nombre) + '<br><span class="small text-muted">' + esc(u.email) + '</span></td><td>' + esc(u.rol) + '</td><td class="small">' + u.consultas_hoy + ' cons. / ' + u.ocr_hoy + ' OCR</td>' +
      '<td>' + (ciud ? '<input class="form-control form-control-sm" style="width:80px" type="number" min="0" max="1000" value="' + (u.cuota_consultas ?? '') + '">' : '—') + '</td>' +
      '<td>' + (ciud ? '<input class="form-control form-control-sm" style="width:80px" type="number" min="0" max="1000" value="' + (u.cuota_ocr ?? '') + '">' : '—') + '</td><td class="text-nowrap"></td>';
    const td = tr.lastElementChild;
    if (ciud) { const g = document.createElement('button'); g.className = 'btn btn-sm btn-outline-primary me-1'; g.textContent = 'Guardar cuotas';
      g.onclick = async () => { const i = tr.querySelectorAll('input'); try { await api('/api/admin/usuarios/' + u.id + '/cuotas', {method: 'POST', body: {cuota_consultas: i[0].value, cuota_ocr: i[1].value}}); cargarU(); } catch (e) { alert(e.message); } }; td.appendChild(g); }
    const b = document.createElement('button'); b.className = 'btn btn-sm btn-outline-' + (u.activo ? 'danger' : 'success'); b.textContent = u.activo ? 'Bloquear' : 'Desbloquear';
    b.onclick = async () => { try { await api('/api/admin/usuarios/' + u.id + '/estado', {method: 'POST', body: {activo: !u.activo}}); cargarU(); } catch (e) { alert(e.message); } };
    td.appendChild(b); if (u.bloqueado_hasta) td.appendChild(document.createTextNode(' ⏳ hasta ' + u.bloqueado_hasta.slice(11, 16)));
    $('tb-u').appendChild(tr);
  });
}
async function cargarA() {
  const l = await api('/api/admin/auditoria');
  $('tb-a').innerHTML = l.map(r => '<tr><td>' + esc(r.fecha) + '</td><td>' + esc(r.rol) + '</td><td>' + esc(r.pregunta_anonima) + '</td><td>' + esc(r.estado_respuesta) + '</td><td>' + r.sin_respaldo + '</td><td>' + r.desde_cache + '</td><td>' + esc(r.normas_citadas) + '</td><td>' + r.latencia_ms + '</td><td><code>' + esc(r.corpus_version) + '</code></td></tr>').join('');
}
async function cargarE() {
  const l = await api('/api/admin/eventos');
  $('tb-e').innerHTML = l.map(r => '<tr><td>' + esc(r.fecha) + '</td><td>' + esc(r.tipo) + '</td><td>' + esc(r.usuario_id) + '</td><td><code>' + esc((r.ip_hash || '').slice(0, 10)) + '</code></td><td>' + esc(r.detalle) + '</td></tr>').join('');
}
const initial=Array.from(document.querySelectorAll('#tabs [data-t]')).find(a=>a.dataset.t===location.hash.slice(1));
if(initial)initial.click();
}
}
if(by('reports')){
  const form=by('filters'),f=form.elements,scope='municipal.filters.'+by('reports').dataset.admin;
  let page=1,applied=null,graph=null,requestId=0,saved=[];
  const say=(id,text)=>by(id).textContent=text;
  const option=(label,value)=>new Option(label,value);
  function items(){
    by('presets').replaceChildren(option('Filtros frecuentes',''));
    saved.forEach((item,i)=>by('presets').add(option(item.title,String(i))));
    by('forget').hidden=true;
  }
  try{
    const entries=JSON.parse(localStorage.getItem(scope)||'[]');
    if(Array.isArray(entries))saved=entries.filter(x=>x&&x.filters&&typeof x.title==='string').slice(0,15);
  }catch(e){say('filterStatus','No se pudieron recuperar los filtros locales.')}
  items();
  function storeFilters(){
    try{localStorage.setItem(scope,JSON.stringify(saved));items();say('filterStatus','Filtros actualizados en este navegador.')}
    catch(e){say('filterStatus','No se pudo guardar en este navegador.')}
  }
  by('saveFilter').onclick=()=>{
    if(!form.reportValidity())return;
    const title=prompt('Nombre del filtro frecuente');
    if(!title?.trim())return;
    const name=title.trim().slice(0,55);
    saved=[{title:name,filters:values()}].concat(saved.filter(x=>x.title!==name)).slice(0,15);
    storeFilters();
  };
  by('forget').onclick=()=>{
    if(by('presets').value==='')return;
    saved.splice(Number(by('presets').value),1);storeFilters();
  };
  function scopeFields(){
    f.area.disabled=f.tipo.value==='uso';
    if(f.area.disabled)f.area.value='';
  }
  function values(){
    const v=Object.fromEntries(new FormData(form));
    v.area=v.area||'';
    return v;
  }
  function states(options,selected){
    f.estado.replaceChildren(option('Todos',''));
    for(const item of new Set(options.concat(selected?[selected]:[])))f.estado.add(option(item,item));
    f.estado.value=selected;
  }
  by('presets').onchange=e=>{
    by('forget').hidden=!e.target.value;
    if(!e.target.value)return;
    const v=saved[Number(e.target.value)].filters;
    for(const k of ['tipo','desde','hasta','estado','area','usuario','rol'])f[k].value=v[k]||'';
    states([],v.estado);scopeFields();loadReport(1);
  };
  function body(params){
    const data=new FormData();
    for(const [k,v] of Object.entries(params))data.append(k,v);
    data.append('csrf_token',CSRF);
    return data;
  }
  function tr(values,tag){
    const row=document.createElement('tr');
    for(const value of values){
      const cell=document.createElement(tag);cell.textContent=value;row.append(cell);
    }
    return row;
  }
  function draw(data){
    if(graph)graph.destroy();
    const points=Object.entries(data.chart);
    const meaningful=points.some(x=>x[1]>0);
    by('reportPlot').parentElement.hidden=!meaningful;
    say('plotTitle',meaningful?data.chart_title:'Sin actividad para el gráfico seleccionado');
    if(!meaningful||!window.Chart)return;
    graph=new Chart(by('reportPlot'),{type:'bar',data:{labels:points.map(x=>x[0]),
      datasets:[{label:data.chart_title,data:points.map(x=>x[1]),backgroundColor:'#0F4C81',borderRadius:5,maxBarThickness:52}]},
      options:{responsive:true,maintainAspectRatio:false,animation:false,plugins:{legend:{display:false}},
      scales:{y:{beginAtZero:true,ticks:{precision:0}},x:{grid:{display:false}}}}});
  }
  async function loadReport(n){
    if(!form.reportValidity())return;
    if(f.desde.value>f.hasta.value){say('reportError','La fecha inicial debe ser anterior o igual a la final.');return}
    const seq=++requestId;
    const params=values();
    by('previewReport').hidden=true;by('reportWait').hidden=false;
    say('reportError','');
    try{
      const data=await api('/admin/reportes/datos',{method:'POST',form:body(Object.assign({pagina:n},params))});
      if(seq!==requestId)return;
      say('filterStatus','');applied=data.filters;page=data.page;
      states(data.states,applied.estado);
      by('areas').replaceChildren();
      for(const name of data.areas)by('areas').append(option(name,name));
      say('reportName',data.title);say('cutoff','Corte '+data.cutoff+' · '+applied.desde+' al '+applied.hasta);
      say('reportVersion',data.version);say('reportNote',data.note);
      by('metrics').replaceChildren();
      for(const [label,value] of data.kpis){
        const card=document.createElement('div'),count=document.createElement('strong');
        card.textContent=label;count.textContent=value;card.append(count);by('metrics').append(card);
      }
      say('rowCount',data.total+' filas · Se exportan todas las páginas');
      say('pageInfo',page+' / '+data.pages);
      by('prevPage').disabled=page<=1;by('nextPage').disabled=page>=data.pages;
      by('reportCols').replaceChildren(tr(data.headers,'th'));by('reportRows').replaceChildren();
      for(const row of data.rows)by('reportRows').append(tr(row,'td'));
      by('reportEmpty').hidden=Boolean(data.total);
      by('previewReport').hidden=false;draw(data);
    }catch(err){if(seq===requestId)say('reportError',err.message)}
    finally{if(seq===requestId)by('reportWait').hidden=true}
  }
  form.oninput=e=>{
    if(e.target===by('presets'))return;
    requestId++;by('previewReport').hidden=true;by('reportWait').hidden=true;
    say('filterStatus','Pulsa Aplicar filtros para actualizar el informe.');
  };
  f.tipo.onchange=()=>{states([],'');scopeFields();loadReport(1)};
  form.onsubmit=e=>{e.preventDefault();say('filterStatus','');loadReport(1)};
  form.onreset=()=>setTimeout(()=>{states([],'');scopeFields();items();say('filterStatus','');loadReport(1)},0);
  by('prevPage').onclick=()=>loadReport(page-1);
  by('nextPage').onclick=()=>loadReport(page+1);
  document.querySelectorAll('[data-format]').forEach(button=>button.onclick=async()=>{
    if(!applied)return;
    const fmt=button.dataset.format,params=body(applied);
    if(fmt==='print'){
      const print=document.createElement('form');
      print.method='post';print.action='/admin/reportes/imprimir';print.target='_blank';print.rel='noopener';
      for(const [key,value] of params){
        const node=document.createElement('input');node.type='hidden';node.name=key;node.value=value;print.append(node);
      }
      document.body.append(print);print.submit();print.remove();return;
    }
    button.disabled=true;say('reportError','');
    try{
      const response=await fetch('/admin/reportes/descargar/'+fmt,{method:'POST',body:params});
      if(!response.ok||response.redirected)throw new Error('Descarga no disponible. Revisa tu sesión y los filtros.');
      const link=document.createElement('a');
      link.href=URL.createObjectURL(await response.blob());
      link.download=response.headers.get('Content-Disposition')?.match(/filename="?([^";]+)/)?.[1]||'Reporte.'+fmt;
      link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
    }catch(err){say('reportError',err.message)}
    finally{button.disabled=false}
  });
  loadReport(1);
}

