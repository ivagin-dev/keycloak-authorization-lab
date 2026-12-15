import React,{useEffect,useState} from 'react'
import {createRoot} from 'react-dom/client'
import Keycloak from 'keycloak-js'
import './style.css'

const kc=new Keycloak({url:'http://localhost:8180/auth',realm:'university',clientId:'portal'})
function App(){
 const [rows,set]=useState<{id:number,message:string}[]>([]), [msg,type]=useState(''), [err,error]=useState('')
 const admin=kc.hasRealmRole('admin'), teacher=kc.hasRealmRole('teacher')
 async function call(path='',method='GET'){
   await kc.updateToken(30)
   const r=await fetch('/api/news'+path,{method,headers:{Authorization:'Bearer '+kc.token,'Content-Type':'application/json'},body:method==='POST'?JSON.stringify({message:msg}):undefined})
   if(!r.ok) throw Error()
   return r.json()
 }
 async function refresh(path='',method='GET'){
   error('')
   try{
     if(method!=='GET'){await call(path,method);type('')}
     set(await call())
   }catch{error('Не удалось выполнить запрос. Обновите страницу.')}
 }
 useEffect(()=>{refresh()},[])
 return <><header><small>УНИВЕРСИТЕТСКИЙ ПОРТАЛ</small><h1>Доска объявлений</h1>{kc.tokenParsed?.name} · {admin?'Администратор':teacher?'Преподаватель':'Студент'}</header>
 <nav><b>Объявления · {rows.length}</b><button onClick={()=>refresh()}>Обновить</button><button className="secondary" onClick={()=>kc.logout({redirectUri:location.origin+'/'})}>Выйти</button></nav>
 {(teacher||admin)&&<form onSubmit={e=>{e.preventDefault();refresh('','POST')}}><input required maxLength={800} value={msg} placeholder="Текст объявления" onChange={e=>type(e.target.value)}/><button>Опубликовать</button></form>}
 <aside>{err}</aside>{!rows.length&&!err&&<article>Объявлений пока нет</article>}
 {rows.map(x=><article key={x.id}><b><p>{x.message}</p></b>{admin&&<button className="secondary" onClick={()=>refresh('/'+x.id,'DELETE')}>Удалить</button>}</article>)}</>
}
const root=createRoot(document.getElementById('root')!)
kc.init({onLoad:'login-required',pkceMethod:'S256',checkLoginIframe:false}).then(ok=>{if(ok)root.render(<App/>)}).catch(()=>root.render(<p>Вход недоступен. Повторите попытку.</p>))
