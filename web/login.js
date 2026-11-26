"use strict";
document.querySelector('#login-form').addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.target.querySelector('button');
  const error = document.querySelector('#login-error');
  button.disabled = true; button.textContent = '로그인 중…'; error.textContent = '';
  try {
    const response = await fetch('/api/auth/login', {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({username:document.querySelector('#username').value,password:document.querySelector('#password').value})});
    if (!response.ok) {const data=await response.json(); throw Error(typeof data.detail==='string'?data.detail:'입력 내용을 확인해 주세요.');}
    location.replace('/');
  } catch (e) {error.textContent=e.message;} finally {button.disabled=false;button.textContent='로그인';}
});
