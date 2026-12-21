"use strict";
let signedIn, sessionEnd, expiryTimer;
async function authRequest(action,form){
 const response=await fetch('/auth/'+action, form ? {method:'POST',headers:{'X-SatyaKhoj':'1'},body:form}: {cache:'no-store'})
 const data=await response.json()
 if(!response.ok)throw Error(data.error||'Request failed.')
 return data
}
function returnToLogin(){
 document.body.replaceChildren()
 location.replace('/')
}
function rememberSession(data){
 signedIn=data.user;sessionEnd=data.expires
 clearTimeout(expiryTimer)
 if(!sessionEnd)return
 expiryTimer=setTimeout(returnToLogin,Math.max(0,sessionEnd*1000-Date.now()+500))
}
async function startWorkspace(){
 const data=await authRequest('session')
 if(!data.user)return returnToLogin()
 rememberSession(data)
 await load(localStorage.satyaKhojCase)
}
async function signOut(){
 await authRequest('logout',new FormData())
 localStorage.setItem('satyakhojSignedOut',String(Date.now()))
 returnToLogin()
}
function accountDialog(){
 if(!sessionEnd){
  show("Investigator profile",
   field("Your name","name",signedIn,"text",'required maxlength="60" autocomplete="name"')+
   '<small>Used for new reviews and history entries.</small>',"profile","Save")
  const form=$("dialog form")
  form.onsubmit=async event=>{
   event.preventDefault()
   const save=form.querySelector("[type=submit]")
   save.disabled=true
   try{
    rememberSession(await authRequest("profile",new FormData(form)))
    modal.close()
    render()
   }catch(e){form.querySelector(".error").textContent=e.message}
   finally{save.disabled=false}
  }
  return
 }
 show('Account','<p>Signed in as <strong>'+h(signedIn)+'</strong></p><hr><h3>Change password</h3>'+
 field('Current password','password','','password','required autocomplete="current-password" maxlength="256"')+
 field('New password','newPassword','','password','required minlength="12" maxlength="256" autocomplete="new-password"')+
 field('Confirm new password','confirm','','password','required minlength="12" maxlength="256" autocomplete="new-password"')+
 '<small>Use at least 12 characters. Other sessions will be signed out.</small><div class="row end">'+btn("signout","Sign out","lock-keyhole")+'<button class="primary" type="submit">Change password</button></div>')
 const form=$('dialog form')
 form.onsubmit=async event=>{
  event.preventDefault()
  const data=new FormData(form),error=form.querySelector('.error'),save=form.querySelector('[type=submit]')
  if(data.get('newPassword')!==data.get('confirm')){error.textContent='Passwords do not match.';return}
  save.disabled=true
  try{rememberSession(await authRequest('password',data));modal.close();toast('Password changed.')}
  catch(e){error.textContent=e.message}
  finally{save.disabled=false}
 }
}
const signInForm=document.getElementById('login')
if(signInForm){
 const form=signInForm,error=form.querySelector('.error'),button=form.querySelector('button')
 authRequest('session').then(data=>{
  if(data.user)return returnToLogin()
  const setup=data.setup
  form.querySelector('h1').textContent=setup?'Create your account':'Sign in'
  document.getElementById('intro').textContent=setup?'Choose a password with at least 12 characters for this computer.':'Use your local SatyaKhoj account.'
  if(setup){
   document.getElementById('confirmation').hidden=false
   form.elements.confirm.required=true
   form.elements.password.autocomplete='new-password'
   form.elements.password.minLength=12
   button.textContent='Create account'
  }
  button.disabled=false
  form.onsubmit=async ev=>{
    ev.preventDefault()
    error.textContent=''
    const fields=new FormData(form)
    if(setup&&fields.get('password')!==fields.get('confirm')){error.textContent='Passwords do not match.';return}
    button.disabled=true
    try{await authRequest(setup?'setup':'login',fields);location.replace('/')}
    catch(e){error.textContent=e.message;button.disabled=false}
  }
 }).catch(()=>error.textContent='Cannot reach SatyaKhoj. Start the local server and reload.')
}else{
 window.addEventListener('storage',e=>{if(e.key==='satyakhojSignedOut')returnToLogin()})
 document.addEventListener('visibilitychange',async()=>{
   if(document.hidden||!signedIn)return
   try{const data=await authRequest('session');if(!data.user||data.user!==signedIn)returnToLogin();else rememberSession(data)}
   catch{returnToLogin()}
 })
}
window.addEventListener('pageshow',event=>{if(event.persisted)location.reload()})
