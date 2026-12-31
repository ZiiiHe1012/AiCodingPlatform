export function connectBackend(api, state, transport, executeBrowserTask, loadPage) {
  const navigation = performance.getEntriesByType('navigation')[0];
  const clientId = (navigation?.type === 'reload' && sessionStorage.getItem('codelab-tab-id')) || crypto.randomUUID();
  sessionStorage.setItem('codelab-tab-id', clientId);
  let profile = null;
  let activeExam = null;
  let session = null;
  let renew;
  let freshDocument = true;
  let draft = null;
  let serverEpoch = Date.now() - performance.now();
  function syncClock(iso) {
    if (iso) serverEpoch = Date.parse(iso) - performance.now();
  }
  function clearLocalSession() {
    localStorage.removeItem('codelab-session-v1');
    sessionStorage.removeItem('codelab-session-v1');
  }
  function request(path, method='GET', data, headers={}) {
    return transport(method, path, data, {
      ...(profile && !(method === 'GET' && path === '/users/me') ? {'X-CodeLab-User':profile.id} : {}),
      ...(session ? {'X-Exam-Session':session} : {}),
      ...headers,
    });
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
    window.opener?.postMessage({type:'codelab-exam-exit', examId:activeExam}, location.origin);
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
    Object.assign(state,{problems:[], exams:[], classes:[], submissions:[], banks:[], users:[], keys:[], audits:[], aiUsage:{}});
    draft = null;
    profile = null;
  }
  async function authenticate(operation, data) {
    const user = await request('/auth/'+operation, 'POST', data);
    clearLocalSession();
    profile = user;
    return user;
  }
  async function projectList(view) {
    const rows = [];
    for (let page=1;;page++) {
      const result = await request('/problems?view='+view+'&page_size=100&page='+page);
      rows.push(...result.items);
      if (!result.items.length || rows.length >= result.total) return rows;
    }
  }
  function upsert(rows,value) {
    const previous=rows.find(r=>r.id===value.id);
    if(previous) Object.assign(previous,value);
    else rows.unshift(value);
    return value;
  }
  async function route(to) {
    let user;
    try { user = await request('/users/me'); }
    catch (error) {
      if (error.status !== 401) throw error;
      if (profile) leave();
      clearLocalSession();
      return null;
    }
    if (profile && (profile.id !== user.id || profile.role !== user.role)) leave();
    profile = user;
    await Promise.all([loadPage(to), loadData(to, user)]);
    return user;
  }
  async function loadData(to, user) {
    const reports = to.path.startsWith('/reports');
    const home = to.path === '/';
    const builder = ['/exams/new','/mock'].includes(to.path);
    const tasks = [];
    if (builder || (home && user.role === 'student') || ['/problems','/admin'].includes(to.path)) {
      const view = builder || to.path === '/admin' ? 'summary' : 'catalog';
      tasks.push(projectList(view).then(rows=>state.problems=rows));
    }
    if (builder) tasks.push(request('/banks').then(rows=>state.banks=rows.filter(b=>b.id!=='builtin').map(b=>b.name)));
    if ((home && user.role !== 'student') || builder || ['/classes','/banks'].includes(to.path)) {
      tasks.push(request('/classes').then(rows=>state.classes=rows));
    }
    if (home || reports || ['/exams','/grades','/leaderboard','/classes'].includes(to.path)) {
      tasks.push(request('/exams').then(rows=>{ state.exams=rows; syncClock(rows[0]?.serverTime); }));
    }
    if (reports || (home && user.role === 'student')) {
      tasks.push(request('/submissions?view=summary').then(rows=>state.submissions=rows));
    }
    await Promise.all(tasks);
    const workspace = to.path.startsWith('/workspace/');
    const eid = workspace ? to.query.exam : (to.name !== 'exam-builder' && to.params.id && to.path.startsWith('/exams/') ? to.params.id : null);
    if (activeExam && (!workspace || activeExam!==eid)) endSession();
    if (eid) {
      const paper = await request('/exams/'+encodeURIComponent(eid)+(workspace ? '' : '?view=overview'));
      syncClock(paper.serverTime);
      upsert(state.exams,paper);
    }
    if (workspace) {
      const pid = to.params.id;
      const exam = eid && state.exams.find(e=>e.id===eid);
      if (exam && (!exam.participating || !exam.problemIds.includes(pid))) return user;
      if(exam && !exam.receipt && !session) {
        activeExam = eid;
        const acquire = async () => {
          const lease = await request('/exams/'+eid+'/sessions','POST',{client_id:clientId, fresh_document:freshDocument});
          freshDocument = false;
          if(activeExam===eid) {
            syncClock(lease.server_time);
            session = lease.session_id;
          }
        };
        await acquire();
        clearInterval(renew); renew=setInterval(async () => {
          try {
            await acquire();
            if (activeExam === eid) window.dispatchEvent(new CustomEvent('codelab-exam-session', {detail: {examId: eid, status: session ? 'connected' : 'readonly'}}));
          } catch {
            if (activeExam === eid) window.dispatchEvent(new CustomEvent('codelab-exam-session', {detail: {examId: eid, status: 'disconnected'}}));
          }
        },30000);
      }
      const scope=eid || 'practice-'+pid;
      const key=profile.id+':'+scope+':'+pid;
      const [saved, usage, project] = await Promise.all([
        exam?.receipt ? null : request('/drafts/'+encodeURIComponent(key)+'?view=changes').catch(error=>{
          if (error.status!==404) throw error;
          return null;
        }),
        request('/ai/usage?scope='+encodeURIComponent(scope)),
        exam ? null : request('/problems/'+encodeURIComponent(pid)),
      ]);
      if (project) upsert(state.problems, project);
      if (saved?.baseVersion) {
        const source = workspaceProblem(pid, eid);
        if (source.version !== saved.baseVersion) throw new Error('题目版本已更新，请刷新后继续。');
        saved.files = { ...source.files, ...saved.files };
        delete saved.baseVersion;
      }
      draft = saved;
      state.aiUsage[profile.id+':'+scope]=usage;
    }
    if (reports) {
      const id = to.params.id || state.submissions.find(row=>row.userId===user.id)?.id;
      if (id) {
        try { upsert(state.submissions, await request('/submissions/'+encodeURIComponent(id))); }
        catch (error) { if (error.status !== 404 && error.status !== 403) throw error; }
      }
    }
  }
  function workspaceProblem(pid,eid) {
    const problem=state.exams.find(e=>e.id===eid)?.snapshots?.find(p=>p.id===pid)||state.problems.find(p=>p.id===pid);
    if(!problem) throw new Error('题目不存在或无权访问');
    return problem;
  }
  function reference(pid,eid) {
    return pid+'@'+workspaceProblem(pid,eid).version;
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
    register:(username,password,nickname,remember,code)=>authenticate('register',{username,password,nickname,remember,code}),
    async saveDraft(key,value) {
      const url='/drafts/'+encodeURIComponent(key);
      const problem=workspaceProblem(key.split(':')[2],activeExam);
      if (!problem.codeLines || !problem.files || !Object.keys(problem.files).every(k=>k in value.files))
        return request(url,'PUT',value);
      const files=Object.fromEntries(Object.entries(value.files).filter(([k,v])=>v!==problem.files[k]));
      const saved=await request(url,'PUT',{...value,baseVersion:problem.version,files});
      return {...value,...saved};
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
    handIn:(eid, drafts, options={})=>request('/exams/'+eid+'/answer-sheet','POST',options),
    run:(pid,files)=>job('/runs',{problem_version_id:reference(pid,activeExam),exam_id:activeExam,files}),
    ai:(message,files,scope,pid,active_file)=>job('/ai/messages',{message,files,scope,active_file,
      problem_version_id:reference(pid,activeExam),exam_id:activeExam}),
  };
  Object.assign(api,remote);
  const sandboxPath=(scope,pid)=>'/workspaces/'+encodeURIComponent(scope)+'/'+encodeURIComponent(pid);
  return {
    route, get live(){return !!profile;},
    get serverNow(){return serverEpoch + performance.now();},
    get draft(){return draft;},
    answerSummary:id=>request('/exams/'+encodeURIComponent(id)+'/answer-summary'),
    get examReadOnly(){return !!activeExam && !session;},
    pairLocalRunner:()=>request('/local-runner/pair','POST',{}),
    preview:(scope,pid,version,actions)=>request(sandboxPath(scope,pid)+'/preview','POST',{version,actions}),
    versions:key=>request('/drafts/'+encodeURIComponent(key)+'/versions'),
    restartDraft:(key,problem_version,versions,whole_exam)=>
      request('/drafts/'+encodeURIComponent(key)+'/restart','POST',{problem_version,versions,whole_exam}),
    restoreDraft:(key,version,expected_version)=>request('/drafts/'+encodeURIComponent(key)+'/restore','POST',{version,expected_version}),
    runCommand:(pid,files,command,update)=>job('/runs',{problem_version_id:reference(pid,activeExam),
      exam_id:activeExam,files,command:command||undefined},update),
    fullCheck:(pid,files,update)=>job('/runs/full-check',{problem_version_id:reference(pid,activeExam),
      exam_id:activeExam,files},update),
    askProject:(pid,files,message,active_file,update,analysis_only)=>job('/ai/messages',{problem_version_id:reference(pid,activeExam),
      exam_id:activeExam,files,message,active_file,analysis_only},update),
    cancelJob,
    usage:scope=>request('/ai/usage?scope='+encodeURIComponent(scope)),
    report:id=>request('/submissions/'+encodeURIComponent(id)+'/report'),
    async logout(){if(profile){await request('/auth/logout','POST',{});leave();}},
    async changePassword(old_password,new_password){await request('/users/me/password','POST',{old_password,new_password});leave();},
    async updateProfile(data){profile=await request('/users/me','PATCH',data);return profile;}
  };
}
