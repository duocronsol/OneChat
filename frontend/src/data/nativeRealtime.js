// Optional mobile bridge: never forward a socket event's payload or credentials.
const WIRE='onechat-native-realtime-v1'
const READY='onechat-native-realtime-ready'
const UUID=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/
const REFRESH=['onechat_inbox','onechat_message_status','onechat_note','onechat_labels','onechat_internal_activity','onechat_internal_message','onechat_voice_incoming','onechat_call_activity','onechat_mention','onechat_reminder','onechat_payment','onechat_availability']
const ACCESS=['onechat_access','onechat_access_changed','onechat_internal_access_changed']
export function installNativeRealtime(socket,host=window,schedule=setTimeout,cancel=clearTimeout){
 let timer=null,pending='',registrationId='',connection=''
 function registration(){
  const r=host.__onechatNativeRealtime
  if(host.top!==host||host.location.protocol!=='https:'||!/^\/onechat(?:\/|$)/.test(host.location.pathname)||typeof host.ReactNativeWebView?.postMessage!=='function'||!r||typeof r.id!=='string'||!UUID.test(r.id)||typeof r.user!=='string'||!r.user||r.user==='Guest'||r.user!==host.onechat_user?.name)return null
  return r.id
 }
 function send(kind,id){if(!id||registration()!==id)return;try{host.ReactNativeWebView.postMessage(JSON.stringify({type:WIRE,id,kind}))}catch{}}
 function reset(){if(timer!==null)cancel(timer);timer=null;pending='';connection=''}
 function attach(){const id=registration();if(id!==registrationId){reset();registrationId=id||''}if(!id)return;const kind=socket.connected?'connected':'disconnected';if(connection!==kind){connection=kind;send(kind,id)}}
 function queue(kind){
  const id=registration();if(!id)return
  if(id!==registrationId){reset();registrationId=id;attach()}
  pending=pending==='access'||kind==='access'?'access':'refresh'
  if(timer!==null)return
  timer=schedule(()=>{timer=null;const next=pending;pending='';send(next,id)},750)
 }
 REFRESH.forEach(event=>socket.on(event,()=>queue('refresh')))
 ACCESS.forEach(event=>socket.on(event,()=>queue('access')))
 for(const event of ['connect','disconnect','connect_error'])socket.on(event,attach)
 host.addEventListener(READY,attach)
 attach()
}
