(function attachFrontendPreview(root, createPreview) {
  if (typeof module === 'object' && module.exports) {
    module.exports = createPreview;
    return;
  }
  const location = new URL(root.location.href);
  const local = location.protocol === 'file:'
    || (location.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname));
  if (!local || root.BMDesktop?.isDesktop) return;
  if (location.searchParams.get('preview') !== '1') {
    const link = document.createElement('a');
    location.searchParams.set('preview', '1');
    location.hash = '/library';
    link.href = location.href;
    link.className = 'frontend-preview-entry';
    link.textContent = '仅预览前端（无需后端）';
    document.querySelector('#loginForm')?.append(link);
    return;
  }

  const preview = createPreview(location.searchParams.get('role'));
  root.BMFrontendPreview = preview;
  document.documentElement.classList.add('is-frontend-preview');
  const toolbar = document.createElement('aside');
  toolbar.className = 'frontend-preview-toolbar';
  toolbar.setAttribute('aria-label', '前端预览导航');
  const label = document.createElement('strong');
  label.textContent = '前端预览 · 示例数据，不连接后端';
  const nav = document.createElement('nav');
  nav.setAttribute('aria-label', '选择预览页面');
  const pages = [
    ['实验库', 'student', '/library'], ['学生', 'student', '/student'],
    ['教师', 'teacher', '/teacher'], ['画布', 'student', '/experiments/91001/canvas'],
    ['知识案例', preview.role, '/rag'], ['个人中心', preview.role, '/personal-center'],
    ['登录页', preview.role, '/login'],
  ];
  pages.forEach(([title, role, hash]) => {
    const url = new URL(location);
    url.searchParams.set('role', role);
    url.hash = hash;
    const link = document.createElement('a');
    link.href = url.href;
    link.textContent = title;
    nav.append(link);
  });
  const exit = document.createElement('a');
  const exitUrl = new URL(location);
  exitUrl.searchParams.delete('preview');
  exitUrl.searchParams.delete('role');
  exitUrl.hash = '/login';
  exit.href = exitUrl.href;
  exit.textContent = '退出预览';
  exit.className = 'frontend-preview-exit';
  toolbar.append(label, nav, exit);
  document.body.append(toolbar);
  if (!location.hash) {
    location.hash = preview.role === 'teacher' ? '/teacher' : '/library';
    root.history.replaceState(null, '', location.href);
  }
})(typeof window === 'undefined' ? globalThis : window, function createFrontendPreview(requestedRole) {
  const role = requestedRole === 'teacher' ? 'teacher' : 'student';
  const user = {
    id: role === 'teacher' ? 92002 : 92001,
    displayName: role === 'teacher' ? '林老师（示例）' : '小林（示例）',
    email: `${role}@example.invalid`, role,
  };
  const stamp = '2026-12-09T02:00:00Z';
  const definitions = [
    ['goal', null, '完成一个任务管理应用', '搭建可运行的任务管理页面，逐步完成新增、筛选和本地保存。', 0, 0, 0],
    ['layout', 'goal', '搭建页面结构', '设计任务列表、输入区域和清晰的空状态。', 1, -330, 210],
    ['interaction', 'goal', '实现任务交互', '新增、完成、删除任务，并按状态筛选。', 1, 330, 210],
    ['storage', 'interaction', '保存与恢复数据', '使用浏览器本地存储，刷新后恢复任务。', 2, 330, 420],
  ];
  const nodes = definitions.map(([key, parentKey, title, description, depth, canvasX, canvasY], index) => ({
    key, parentKey, title, description, depth, canvasX, canvasY,
    nodeId: 93001 + index, stage: depth ? '功能实现' : '实验目标', orderIndex: index,
    estimatedMinutes: depth ? 90 : 30,
    prerequisiteKeys: parentKey ? [parentKey] : [],
    acceptanceCriteriaVersion: 1, acceptanceCriteriaSource: 'generated',
    acceptanceCriteria: [{ criterion: '能够现场演示本节点成果', verificationMethod: 'manual_demo', expectedEvidence: description }],
    tasks: [
      { taskId: 94001 + index * 2, title: '完成实现并自检', description, validationType: 'manual', validationConfig: {} },
      { taskId: 94002 + index * 2, title: '记录验证结果', description: '准备演示步骤与测试记录。', validationType: 'manual', validationConfig: {} },
    ],
  }));
  const experiment = {
    id: 91001, experimentId: 91001, name: '任务管理应用 · 示例实验',
    description: '用一个完整的小项目练习页面、交互与数据保存。此内容仅用于界面预览。',
    learningGoal: '构建并演示任务管理应用', difficulty: 'beginner', durationMinutes: 300,
    status: 'draft', visibility: 'private', createdAt: stamp, updatedAt: stamp, nodes,
  };
  const courses = [{
    id: 95001, name: '软件工程实践 · 示例课程', inviteCode: 'PREVIEW', memberCount: 2,
    experiments: [{ experimentId: 91001, name: experiment.name }],
  }];
  const bugs = [{
    id: 96001, experimentId: 91001, runId: 97001, nodeId: 93003, courseId: 95001,
    studentId: 92001, title: '列表更新后筛选状态丢失 · 示例案例',
    problem: '重新渲染任务列表时，没有沿用当前选择的筛选条件。',
    solution: '将筛选条件作为独立状态保存，所有渲染入口使用同一状态。',
    technologyStack: 'JavaScript', status: 'approved', visibility: 'experiment',
    vectorStatus: 'indexed', createdAt: stamp, updatedAt: stamp,
  }];
  const envelope = {
    status: 'ready_for_confirmation',
    assistantMessage: '【示例回复】我们将完成一个可运行的任务管理应用。这里仅演示规划界面，没有调用 AI 或保存数据。',
    intent: { raw_request: experiment.learningGoal, observable_outcome: experiment.learningGoal, target_artifact: '可运行的任务管理页面' },
    missing_critical_fields: [], assumptions: [], next_question: null,
  };
  const copy = (value) => JSON.parse(JSON.stringify(value));
  const readOnlyError = () => Object.assign(new Error('前端预览模式：该操作需要后端，示例数据不会保存。请通过下方导航继续浏览。'), { code: 'FRONTEND_PREVIEW_READ_ONLY' });
  return {
    enabled: true, role,
    async request(path, options = {}) {
      if (options.signal?.aborted) throw Object.assign(new Error('请求已取消。'), { name: 'AbortError' });
      const method = (options.method || 'GET').toUpperCase();
      const url = new URL(path, 'https://preview.invalid');
      const route = url.pathname;
      // Only the planning screens are simulated; persisted mutations and credentials are never returned.
      if (method === 'POST' && route === '/experiment-creation/sessions') return { sessionId: 'preview-session' };
      if (method === 'POST' && route === '/experiment-creation/sessions/preview-session/messages') return copy(envelope);
      if (method === 'POST' && route === '/experiment-creation/sessions/preview-session/direction/confirm') return copy({ ...envelope, status: 'confirmed' });
      if (method === 'PATCH' && route === '/experiment-creation/sessions/preview-session/configuration') return { sessionId: 'preview-session' };
      if (method === 'POST' && route === '/experiment-creation/sessions/preview-session/plan') {
        return copy({ planId: 'preview-plan', version: 1, title: experiment.name, purpose: ['示例方案：体验学习树和任务展示；不会创建正式实验。'], nodes });
      }
      if (method === 'POST' && route === '/auth/logout') return null;
      if (method !== 'GET') throw readOnlyError();

      if (route === '/me') return copy(user);
      if (route === '/me/profile') return copy({ ...user, gitAuthorName: 'preview-user', gitAuthorEmail: user.email });
      if (route === '/courses') return copy(courses);
      if (['/experiments/mine', '/experiments/drafts', '/teacher/experiments'].includes(route)) return copy([experiment]);
      if (route === '/experiments/91001') return copy(experiment);
      if (route === '/experiment-creation/sessions/drafts') return [];
      if (route === '/teacher/personal-experiments/reviewable') return [];
      if (route === '/courses/95001/git-repository') return { repositoryUrl: null };
      if (route === '/bugs' || route === '/teacher/experiments/91001/bugs') return copy(bugs);
      if (route === '/teacher/experiments/91001/runs') return [];
      if (route === '/teacher/experiments/91001/acceptance-criteria') {
        return copy(nodes.map((node) => ({ nodeId: node.nodeId, nodeCode: node.key, nodeName: node.title, criteria: node.acceptanceCriteria, version: 1, source: 'generated' })));
      }
      if (/^\/teacher\/experiments\/91001\/nodes\/\d+\/acceptance-criteria\/history$/.test(route)) return [];
      if (route === '/teacher/courses/95001/dashboard') {
        return copy({
          courseName: courses[0].name, memberCount: 2, experimentCount: 1,
          students: [
            { displayName: user.role === 'teacher' ? '小林（示例）' : user.displayName, email: 'student@example.invalid', experimentName: experiment.name, runStatus: 'not_started', totalNodes: 4, completedNodes: 0, totalTasks: 8, completedTasks: 0, runId: null, lastOpenedAt: null },
            { displayName: '小周（示例）', email: 'zhou@example.invalid', experimentName: experiment.name, runStatus: 'not_started', totalNodes: 4, completedNodes: 0, totalTasks: 8, completedTasks: 0, runId: null, lastOpenedAt: null },
          ],
        });
      }
      throw Object.assign(new Error('前端预览暂未提供此区域的示例数据。此请求没有发送到后端。'), { code: 'FRONTEND_PREVIEW_UNAVAILABLE' });
    },
  };
});
