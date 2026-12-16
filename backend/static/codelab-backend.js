// Same-origin transport for the bundled Vue client. Demo accounts keep their original methods.
export function connectBackend(api, state, ApiError, executeBrowserTask) {
  const original = { ...api };
  const navigation = performance.getEntriesByType('navigation')[0];
  const clientId = (navigation?.type === 'reload' && sessionStorage.getItem('codelab-tab-id')) || crypto.randomUUID();
  sessionStorage.setItem('codelab-tab-id', clientId);
  let profile = null;
  let activeExam = null;
  let session = null;
  let renew;
  let freshDocument = true;
  let localState;
  const copy = value => JSON.parse(JSON.stringify(value));
  const keys = ['problems', 'exams', 'classes', 'submissions', 'banks', 'users', 'keys', 'audits', 'aiUsage'];
  function clearLocalSession() {
    localStorage.removeItem('codelab-session-v1');
    sessionStorage.removeItem('codelab-session-v1');
  }
  async function request(path, method='GET', data, headers={}) {
    const res = await fetch('/api/v1' + path, {
      method, credentials:'same-origin', cache:'no-store',
      headers:{'Content-Type':'application/json', ...(profile && method !== 'GET' ? {'X-CodeLab-User':profile.id} : {}), ...(session ? {'X-Exam-Session':session} : {}), ...headers},
      body:data === undefined ? undefined : JSON.stringify(data),
    });
    const reply = await res.json();
    if (!res.ok) throw new ApiError(res.status, reply.message, reply.request_id);
    return reply.data;
  }
  function endSession() {
    clearInterval(renew);
    if (activeExam && session) request('/exams/'+activeExam+'/sessions','DELETE').catch(()=>{});
    activeExam = session = null;
  }
  window.addEventListener('pagehide', () => {
    if (!activeExam || !session) return;
    fetch('/api/v1/exams/'+encodeURIComponent(activeExam)+'/sessions', {
      method:'DELETE', credentials:'same-origin', keepalive:true,
      headers:{'X-Exam-Session':session,'X-CodeLab-User':profile.id}
    }).catch(()=>{});
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted && activeExam) location.reload();
  });
  function leave() {
    endSession();
    if (profile) {
      const prefixes=['codelab-draft-','codelab-chat-','codelab-unsynced-','codelab-submit-'].map(p=>p+profile.id+':');
      for (const key of Object.keys(sessionStorage)) {
        if (prefixes.some(prefix=>key.startsWith(prefix))) sessionStorage.removeItem(key);
      }
    }
    if (localState) Object.assign(state,localState);
    localState = undefined;
    profile = null;
  }
  async function authenticate(operation, data) {
    const user = await request('/auth/'+operation, 'POST', data);
    clearLocalSession();
    await load(user);
    return user;
  }
  async function projectList(manage=false) {
    const rows = [];
    for (let page=1;;page++) {
      const result = await request('/problems?page_size=100&page='+page+(manage?'&manage=1':''));
      rows.push(...result.items);
      if (!result.items.length || rows.length >= result.total) return rows;
    }
  }
  async function load(user) {
    const [problems, exams, submissions, classes, banks] = await Promise.all([
      projectList(), request('/exams'), request('/submissions'), request('/classes'), request('/banks')
    ]);
    if (!localState) localState = Object.fromEntries(keys.map(k=>[k,copy(state[k])]));
    profile = user;
    Object.assign(state,{problems,exams,submissions,classes,
      banks:banks.filter(b=>b.id!=='builtin').map(b=>b.name),users:[],keys:[],audits:[],aiUsage:{}});
  }
  function upsert(rows,value) {
    const previous=rows.find(r=>r.id===value.id);
    if(previous) Object.assign(previous,value);
    else rows.unshift(value);
    return value;
  }
  async function route(to, localUser) {
    let user;
    try { user = await request('/users/me'); }
    catch (error) {
      if (error.status !== 401) throw error;
      if (profile) leave();
      clearLocalSession();
      return null;
    }
    if (!profile || profile.id !== user.id || profile.role !== user.role) {
      if (profile) leave();
      clearLocalSession();
      await load(user);
    } else {
      profile = user;
    }
    const manageProjects = to.path === '/banks' || to.path.startsWith('/problem-edit');
    if (manageProjects || ['/problems','/exams/new','/mock'].includes(to.path)) {
      const [problems,banks] = await Promise.all([projectList(manageProjects),request('/banks')]);
      state.problems = problems;
      state.banks = banks.filter(b => b.id !== 'builtin').map(b => b.name);
    }
    if (['/classes','/exams/new'].includes(to.path)) state.classes = await request('/classes');
    if (['/exams','/grades','/leaderboard'].includes(to.path)) state.exams = await request('/exams');
    const workspace = to.path.startsWith('/workspace/');
    const eid = workspace ? to.query.exam : (to.name !== 'exam-builder' && to.params.id && to.path.startsWith('/exams/') ? to.params.id : null);
    if (activeExam && (!workspace || activeExam!==eid)) endSession();
    if (eid) upsert(state.exams,await request('/exams/'+encodeURIComponent(eid)));
    if (workspace) {
      const pid = to.params.id;
      if(eid && !state.exams.find(e=>e.id===eid)?.receipt && !session) {
        activeExam = eid;
        const acquire = async () => {
          const lease = await request('/exams/'+eid+'/sessions','POST',{client_id:clientId, fresh_document:freshDocument});
          freshDocument = false;
          if(activeExam===eid) session = lease.session_id;
        };
        await acquire();
        clearInterval(renew); renew=setInterval(()=>acquire().catch(()=>{}),30000);
      }
      const scope=eid || 'practice-'+pid;
      const key=profile.id+':'+scope+':'+pid;
      try {
        const draft=await request('/drafts/'+encodeURIComponent(key));
        sessionStorage.setItem('codelab-draft-'+key,JSON.stringify(draft));
        sessionStorage.setItem('codelab-chat-'+key,JSON.stringify(draft.aiHistory||[]));
      } catch(e) {
        if(e.status!==404)throw e;
        sessionStorage.removeItem('codelab-draft-'+key);
        sessionStorage.removeItem('codelab-chat-'+key);
      }
      const usage=await request('/ai/usage?scope='+encodeURIComponent(scope));
      state.aiUsage[profile.id+':'+scope]=usage;
    }
    if (to.path.startsWith('/reports') || to.path==='/') {
      state.submissions=await request('/submissions');
      if (to.path.startsWith('/reports/') && to.params.id &&
          !state.submissions.some(row => row.id === to.params.id)) {
        try { upsert(state.submissions, await request('/submissions/'+encodeURIComponent(to.params.id))); }
        catch (error) { if (error.status !== 404 && error.status !== 403) throw error; }
      }
    }
    return profile;
  }
  function reference(pid,eid) {
    const problem=state.exams.find(e=>e.id===eid)?.snapshots?.find(p=>p.id===pid)||state.problems.find(p=>p.id===pid);
    if(!problem) throw new Error('题目不存在或无权访问');
    return pid+'@'+problem.version;
  }
  const runsInTab = new Map();
  async function cancelJob(id) {
    runsInTab.get(id)?.abort();
    return request('/jobs/'+encodeURIComponent(id)+'/cancel','POST',{});
  }
  async function runInTab(jobId, task) {
    const controller = new AbortController();
    runsInTab.set(jobId,controller);
    const timeout = setTimeout(()=>controller.abort(), (task.seconds + 15) * 1000);
    let result;
    try {
      const {code,output} = await executeBrowserTask(task,controller.signal);
      result = {code,output:String(output).slice(-32768),timed_out:false};
    } catch(error) {
      result = controller.signal.aborted ? {code:124,output:'本次浏览器运行已停止。',timed_out:true}
        : {error:String(error.message || error).slice(0,500)};
    } finally {
      clearTimeout(timeout);
      runsInTab.delete(jobId);
    }
    await request('/jobs/'+jobId+'/browser-result','POST',{id:task.id,...result});
  }
  async function job(path, data, update) {
    const accepted=await request(path,'POST',{...data, browser:!!executeBrowserTask, async:true});
    update?.({id:accepted.id,status:'queued',events:[]});
    for (;;) {
      const task=await request('/jobs/'+accepted.id);
      update?.(task);
      if(task.browser_task) {
        await runInTab(accepted.id,task.browser_task);
        continue;
      }
      if (!['queued','running'].includes(task.status)) {
        if(['done','code_error'].includes(task.status))return task.result;
        throw new Error(task.error||'任务未完成');
      }
      await new Promise(resolve=>setTimeout(resolve,750));
    }
  }
  const remote={
    login:(username,password,remember)=>authenticate('login',{username,password,remember}),
    register:(username,password,nickname,remember)=>authenticate('register',{username,password,nickname,remember}),
    async saveDraft(key,draft) {
      try {
        const result=await request('/drafts/'+encodeURIComponent(key),'PUT',draft);
        sessionStorage.setItem('codelab-draft-'+key,JSON.stringify(result));
        return result;
      } catch(e) {
        if(e.status===409) {
          const confirmed=await request('/drafts/'+encodeURIComponent(key)).catch(()=>null);
          if(confirmed)sessionStorage.setItem('codelab-draft-'+key,JSON.stringify(confirmed));
        }
        throw e;
      }
    },
    async submit(pid,files,explanation,idempotencyKey,eid,history=[]) {
      return upsert(state.submissions,await request('/submissions','POST',{problem_version_id:reference(pid,eid),
        files,explanation,exam_id:eid,ai_history:history},{'Idempotency-Key':idempotencyKey}));
    },
    submission:id=>request('/submissions/'+id),
    async review(id,reason) { await request('/submissions/'+id+'/reviews','POST',{reason}); upsert(state.submissions,await remote.submission(id)); },
    async createExam(exam) {
      const created=await request(exam.personal?'/mock-exams':'/exams','POST',exam);
      exam.id=created.id;
      return upsert(state.exams,created);
    },
    async handIn(eid) {
      const sheet=await request('/exams/'+eid+'/answer-sheet','POST',{});
      upsert(state.exams,await request('/exams/'+eid)); return sheet;
    },
    run:(pid,files)=>job('/runs',{problem_version_id:reference(pid,activeExam),exam_id:activeExam,files}),
    ai:(message,files,scope,pid,active_file)=>job('/ai/messages',{message,files,scope,active_file,
      problem_version_id:reference(pid,activeExam),exam_id:activeExam}),
  };
  for(const [name,handler] of Object.entries(remote)) {
    api[name]=(...args)=>profile||name==='login'||name==='register'?handler(...args):original[name](...args);
  }
  const sandboxPath=(scope,pid)=>'/workspaces/'+encodeURIComponent(scope)+'/'+encodeURIComponent(pid);
  return {
    route, get live(){return !!profile;},
    get examReadOnly(){return !!activeExam && !session;},
    workspace:(scope,pid)=>request(sandboxPath(scope,pid)+(executeBrowserTask ? '?runtime=browser' : '')),
    pairLocalRunner:()=>request('/local-runner/pair','POST',{}),
    preview:(scope,pid,version,actions)=>request(sandboxPath(scope,pid)+'/preview','POST',{version,actions}),
    versions:key=>request('/drafts/'+encodeURIComponent(key)+'/versions'),
    async restoreDraft(key,version,expected_version) {
      const draft=await request('/drafts/'+encodeURIComponent(key)+'/restore','POST',{version,expected_version});
      sessionStorage.setItem('codelab-draft-'+key,JSON.stringify(draft));
      return draft;
    },
    runCommand:(pid,files,command,update)=>job('/runs',{problem_version_id:reference(pid,activeExam),
      exam_id:activeExam,files,command:command||undefined},update),
    fullCheck:(pid,files,update)=>job('/runs/full-check',{problem_version_id:reference(pid,activeExam),
      exam_id:activeExam,files},update),
    askProject:(pid,files,message,active_file,update)=>job('/ai/messages',{problem_version_id:reference(pid,activeExam),
      exam_id:activeExam,files,message,active_file},update),
    cancelJob,
    usage:scope=>request('/ai/usage?scope='+encodeURIComponent(scope)),
    report:id=>request('/submissions/'+encodeURIComponent(id)+'/report'),
    async logout(){if(profile){await request('/auth/logout','POST',{});leave();}},
    async changePassword(old_password,new_password){await request('/users/me/password','POST',{old_password,new_password});leave();},
    async updateProfile(data){profile=await request('/users/me','PATCH',data);return profile;}
  };
}
