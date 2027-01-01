export function connectBackend(api, state, transport, executeBrowserTask) {
  const navigation = performance.getEntriesByType('navigation')[0];
  const clientId = (navigation?.type === 'reload' && sessionStorage.getItem('codelab-tab-id')) || crypto.randomUUID();
  sessionStorage.setItem('codelab-tab-id', clientId);
  let profile = null;
  let activeExam = null;
  let session = null;
  let renew;
  let freshDocument = true;
  let draft = null;
  let historyPage = 0;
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
  async function renewSession() {
    const eid = activeExam;
    if (!eid) return;
    const lease = await request('/exams/'+eid+'/sessions','POST',{client_id:clientId, fresh_document:freshDocument});
    if (activeExam === eid) {
      freshDocument = false;
      syncClock(lease.server_time);
      session = lease.session_id;
    }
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
    historyPage = 0;
    state.learning = state.historyTotal = undefined;
    draft = null;
    profile = null;
  }
  async function authenticate(operation, data) {
    const user = await request('/auth/'+operation, 'POST', data);
    clearLocalSession();
    profile = user;
    return user;
  }
  async function projectList() {
    const rows = [];
    for (let page=1;;page++) {
      const result = await request('/problems?view=summary&page_size=100&page='+page);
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
  const submissionSummary = id => request('/submissions/'+encodeURIComponent(id)+'?view=summary');
  async function moreHistory() {
    const rows = state.submissions, page = historyPage + 1;
    if (page > 1 && rows.length >= state.historyTotal) return;
    const result = await request('/submissions?view=summary&page='+page);
    if (rows !== state.submissions || page !== historyPage+1) return;
    historyPage = page;
    state.historyTotal = result.total;
    const seen = new Set(rows.map(row=>row.id));
    rows.push(...result.items.filter(row=>!seen.has(row.id)));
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
    const reports = to.path.startsWith('/reports');
    const home = to.path === '/';
    const builder = ['/exams/new','/mock'].includes(to.path);
    const tasks = [];
    if (builder || (home && user.role === 'student') || ['/problems','/admin'].includes(to.path)) {
      tasks.push(projectList().then(rows=>state.problems=rows));
    }
    if (builder) tasks.push(request('/banks').then(rows=>state.banks=rows.filter(b=>b.id!=='builtin').map(b=>b.name)));
    if (home || builder || ['/classes','/banks'].includes(to.path)) {
      tasks.push(request('/classes').then(rows=>state.classes=rows));
    }
    if (home || (reports && !historyPage) || ['/exams','/grades','/leaderboard','/classes'].includes(to.path)) {
      tasks.push(request('/exams').then(rows=>{ state.exams=rows; syncClock(rows[0]?.serverTime); }));
    }
    if (!reports) historyPage = 0;
    if (reports && !historyPage) {
      state.submissions = [];
      tasks.push(moreHistory());
    }
    if (home && user.role === 'student') {
      tasks.push(request('/submissions?view=activity').then(({recent,...learning})=>{
        state.learning = learning;
        state.submissions = recent;
      }));
    }
    await Promise.all(tasks);
    const workspace = to.path.startsWith('/workspace/');
    const overview = to.name === 'exam-overview';
    const eid = workspace ? to.params.examId || to.query.exam
      : to.path.startsWith('/exams/') && to.name !== 'exam-builder' && to.params.id;
    if (activeExam && (!workspace || activeExam!==eid)) endSession();
    let exam;
    if (eid) {
      const view = workspace && !overview ? '?problem='+encodeURIComponent(to.params.id) : '?view=summary';
      exam = await request('/exams/'+encodeURIComponent(eid)+view);
      syncClock(exam.serverTime);
      if (!workspace || overview || !exam.participating || !exam.problemIds.includes(to.params.id)) {
        upsert(state.exams,exam);
        if (!overview) return user;
      }
    }
    if (workspace) {
      const pid = to.params.id;
      if (exam && (!exam.participating || !exam.problemIds.length)) return user;
      if(exam && !exam.receipt && !session) {
        activeExam = eid;
        await renewSession();
        clearInterval(renew);
        renew=setInterval(()=>renewSession().catch(()=>{}),30000);
      }
      if (overview) return user;
      const scope=eid || 'practice-'+pid;
      const key=profile.id+':'+scope+':'+pid;
      const [saved, usage, project] = await Promise.all([
        exam ? exam.currentDraft : request('/drafts/'+encodeURIComponent(key)+'?view=changes').catch(error=>{
          if (error.status!==404) throw error;
          return null;
        }),
        request('/ai/usage?scope='+encodeURIComponent(scope)),
        exam ? null : request('/problems/'+encodeURIComponent(pid)),
      ]);
      draft = saved;
      if (saved?.baseVersion) {
        const template = exam ? exam.snapshots[0] : project;
        if (template.version !== saved.baseVersion) {
          if (exam) throw new Error('草稿对应的题目版本已变化');
          draft = await request('/drafts/'+encodeURIComponent(key));
        } else {
          draft = {...saved, files:{...template.files, ...saved.files}};
          delete draft.baseVersion;
        }
      }
      if (exam) {
        delete exam.currentDraft;
        upsert(state.exams, exam);
      }
      if (project) upsert(state.problems, project);
      state.aiUsage[profile.id+':'+scope]=usage;
    }
    if (reports) {
      let id = to.params.id;
      if (!id && to.query.exam) {
        const rows = await request('/submissions?view=summary&exam='+encodeURIComponent(to.query.exam));
        id = rows.find(row=>row.kind==='final')?.id;
      } else if (!id) id = state.submissions[0]?.id;
      if (id) {
        try { upsert(state.submissions, await submissionSummary(id)); }
        catch (error) { if (error.status !== 404 && error.status !== 403) throw error; }
      }
    }
    return profile;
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
    let failures = 0;
    for (;;) {
      let task;
      try {
        task = await request('/jobs/'+accepted.id);
        failures = 0;
      } catch (error) {
        // The server already accepted the job. Retry only its status request.
        if (![502,503,504].includes(error.status) || (navigator.onLine && ++failures > 4)) throw error;
        if (navigator.onLine) await new Promise(resolve=>setTimeout(resolve,1500));
        else await new Promise(resolve=>window.addEventListener('online',resolve,{once:true}));
        continue;
      }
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
  function changes(problem, files) {
    if (!problem.codeLines || !problem.files || !Object.keys(problem.files).every(k=>k in files))
      return {files};
    return {baseVersion:problem.version,
      files:Object.fromEntries(Object.entries(files).filter(([k,v])=>v!==problem.files[k]))};
  }
  const remote={
    login:(username,password,remember)=>authenticate('login',{username,password,remember}),
    register:(username,password,nickname,remember,code)=>authenticate('register',{username,password,nickname,remember,code}),
    async saveDraft(key,value) {
      const url='/drafts/'+encodeURIComponent(key);
      const problem=workspaceProblem(key.split(':')[2],activeExam);
      const saved=await request(url,'PUT',{...value,...changes(problem,value.files)});
      return {...value,...saved};
    },
    async submit(pid,files,explanation,idempotencyKey,eid,history=[]) {
      return upsert(state.submissions,await request('/submissions','POST',{problem_version_id:reference(pid,eid),
        ...changes(workspaceProblem(pid,eid),files),explanation,exam_id:eid,ai_history:history},{'Idempotency-Key':idempotencyKey,Prefer:'return=minimal'}));
    },
    submission:id=>request('/submissions/'+id),
    async review(id,reason) { await request('/submissions/'+id+'/reviews','POST',{reason}); upsert(state.submissions,await submissionSummary(id)); },
    async createExam(exam) {
      const created=await request((exam.personal?'/mock-exams':'/exams')+'?view=summary','POST',exam);
      exam.id=created.id;
      return upsert(state.exams,created);
    },
    handIn:(eid, drafts, options={})=>request('/exams/'+eid+'/answer-sheet?view=summary','POST',options),
    run:(pid,files)=>job('/runs',{problem_version_id:reference(pid,activeExam),exam_id:activeExam,files}),
    ai:(message,files,scope,pid,active_file)=>job('/ai/messages',{message,files,scope,active_file,
      problem_version_id:reference(pid,activeExam),exam_id:activeExam}),
  };
  Object.assign(api,remote);
  const sandboxPath=(scope,pid)=>'/workspaces/'+encodeURIComponent(scope)+'/'+encodeURIComponent(pid);
  return {
    route, moreHistory, submissionSummary, renewSession, get live(){return !!profile;},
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
