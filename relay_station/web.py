APP_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>AI API 中转站</title>
  <style>
    :root {
      --bg: #f6f7f9;
      --panel: #ffffff;
      --ink: #172033;
      --muted: #687386;
      --line: #dfe4ea;
      --accent: #1d7a8c;
      --accent-2: #8a5a16;
      --danger: #b42318;
      --ok: #237a3b;
      --shadow: 0 10px 24px rgba(31, 42, 68, .08);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
      background: var(--bg);
      color: var(--ink);
    }
    header {
      height: 58px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0 22px;
      background: #ffffff;
      border-bottom: 1px solid var(--line);
      position: sticky;
      top: 0;
      z-index: 2;
    }
    .brand {
      display: flex;
      align-items: baseline;
      gap: 10px;
      font-weight: 700;
      font-size: 18px;
    }
    .brand small { color: var(--muted); font-weight: 500; }
    main {
      display: grid;
      grid-template-columns: 260px minmax(0, 1fr);
      min-height: calc(100vh - 58px);
    }
    nav {
      border-right: 1px solid var(--line);
      background: #fbfcfd;
      padding: 18px 12px;
    }
    nav button {
      width: 100%;
      border: 0;
      background: transparent;
      text-align: left;
      padding: 11px 12px;
      border-radius: 8px;
      color: var(--ink);
      cursor: pointer;
      font-size: 14px;
    }
    nav button.active {
      background: #e7f3f5;
      color: #0f5f6f;
      font-weight: 650;
    }
    section {
      padding: 22px;
      display: none;
    }
    section.active { display: block; }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 14px;
      margin-bottom: 16px;
    }
    .panel {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: var(--shadow);
      padding: 16px;
    }
    .metric {
      font-size: 28px;
      font-weight: 760;
      margin-top: 6px;
    }
    .muted { color: var(--muted); }
    .row {
      display: flex;
      gap: 10px;
      align-items: center;
      flex-wrap: wrap;
    }
    input, textarea, select {
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 10px 11px;
      font: inherit;
      background: #ffffff;
      color: var(--ink);
    }
    textarea { min-height: 110px; resize: vertical; }
    label {
      display: block;
      font-size: 13px;
      color: var(--muted);
      margin: 10px 0 6px;
    }
    button.primary, button.secondary, button.danger {
      border: 0;
      border-radius: 8px;
      padding: 10px 13px;
      cursor: pointer;
      color: #ffffff;
      font-weight: 650;
      white-space: nowrap;
    }
    button.primary { background: var(--accent); }
    button.secondary { background: var(--accent-2); }
    button.danger { background: var(--danger); }
    button.ghost {
      border: 1px solid var(--line);
      background: #ffffff;
      color: var(--ink);
      border-radius: 8px;
      padding: 9px 12px;
      cursor: pointer;
    }
    .chat {
      height: 58vh;
      overflow: auto;
      padding: 12px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fbfcfd;
      margin-bottom: 12px;
    }
    .msg {
      max-width: 860px;
      padding: 10px 12px;
      border-radius: 8px;
      margin: 8px 0;
      white-space: pre-wrap;
      line-height: 1.55;
    }
    .msg.user { margin-left: auto; background: #dff0f3; }
    .msg.assistant { background: #ffffff; border: 1px solid var(--line); }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
    }
    th, td {
      border-bottom: 1px solid var(--line);
      padding: 9px 8px;
      text-align: left;
      vertical-align: top;
    }
    th { color: var(--muted); font-weight: 650; }
    code {
      background: #eef1f4;
      border-radius: 6px;
      padding: 2px 5px;
      word-break: break-all;
    }
    .notice {
      padding: 10px 12px;
      border-radius: 8px;
      border: 1px solid var(--line);
      background: #fffdf5;
      color: #604414;
      margin-bottom: 12px;
      display: none;
    }
    .notice.show { display: block; }
    .login {
      max-width: 380px;
      margin: 8vh auto;
    }
    .hidden { display: none !important; }
    @media (max-width: 820px) {
      main { grid-template-columns: 1fr; }
      nav {
        display: flex;
        overflow-x: auto;
        border-right: 0;
        border-bottom: 1px solid var(--line);
      }
      nav button { width: auto; min-width: 92px; }
      section { padding: 16px; }
    }
  </style>
</head>
<body>
  <header>
    <div class="brand">AI API 中转站 <small id="userBadge">未登录</small></div>
    <div class="row">
      <button class="ghost" id="refreshBtn">刷新</button>
      <button class="ghost" id="logoutBtn">退出</button>
    </div>
  </header>

  <div id="loginView" class="login panel">
    <h2>登录</h2>
    <label>用户名</label>
    <input id="loginUser" value="admin" autocomplete="username">
    <label>密码</label>
    <input id="loginPass" type="password" value="admin123456" autocomplete="current-password">
    <div class="row" style="margin-top: 14px">
      <button class="primary" id="loginBtn">进入</button>
    </div>
    <p class="muted">首次本地启动默认管理员为 admin / admin123456，请在正式使用前修改环境变量。</p>
  </div>

  <main id="appView" class="hidden">
    <nav>
      <button data-tab="dashboard" class="active">总览</button>
      <button data-tab="chat">聊天</button>
      <button data-tab="token">API Token</button>
      <button data-tab="usage">消费明细</button>
      <button data-tab="docs">接口文档</button>
      <button data-tab="admin" id="adminTab">管理</button>
    </nav>

    <section id="dashboard" class="active">
      <div class="grid">
        <div class="panel"><div class="muted">总余额</div><div class="metric" id="balance">-</div></div>
        <div class="panel"><div class="muted">免费额度</div><div class="metric" id="freePoints">-</div></div>
        <div class="panel"><div class="muted">项目额度</div><div class="metric" id="projectPoints">-</div></div>
        <div class="panel"><div class="muted">累计消耗</div><div class="metric" id="usedPoints">-</div></div>
      </div>
      <div class="notice show">内部 Token 只用于本平台。真实供应商 Key 由后端保存，网页和用户 API 都不会展示真实 Key。</div>
    </section>

    <section id="chat">
      <div class="row" style="margin-bottom: 10px">
        <select id="modelLevel" style="max-width: 180px">
          <option value="basic">基础模型</option>
          <option value="standard" selected>标准模型</option>
          <option value="advanced">高级模型</option>
        </select>
        <select id="taskType" style="max-width: 220px">
          <option value="research_chat">科研问答</option>
          <option value="translation">翻译润色</option>
          <option value="code_help">代码辅助</option>
          <option value="summary">摘要提取</option>
        </select>
      </div>
      <div class="chat" id="chatBox"></div>
      <textarea id="chatInput" placeholder="输入要发送给模型的内容"></textarea>
      <div class="row" style="margin-top: 10px">
        <button class="primary" id="sendBtn">发送</button>
        <button class="ghost" id="clearChatBtn">清空</button>
      </div>
    </section>

    <section id="token">
      <div class="panel">
        <h3>内部 API Token</h3>
        <p class="muted">Token 只会在重置时显示一次。泄露后可以立刻重置，旧 Token 会失效。</p>
        <div class="row">
          <button class="secondary" id="resetTokenBtn">重置 Token</button>
        </div>
        <p id="newTokenLine"></p>
      </div>
      <div class="panel" style="margin-top: 14px">
        <h3>Token 列表</h3>
        <div id="tokenTable"></div>
      </div>
    </section>

    <section id="usage">
      <div class="panel">
        <h3>最近消费</h3>
        <div id="usageTable"></div>
      </div>
    </section>

    <section id="docs">
      <div class="panel">
        <h3>科研 API 调用</h3>
        <p>聊天接口：<code>POST /api/v1/llm/chat</code></p>
        <pre><code>{
  "model_level": "standard",
  "task_type": "research_chat",
  "messages": [{"role": "user", "content": "请总结这段实验结果"}]
}</code></pre>
        <p>OpenAI 兼容接口：<code>POST /v1/chat/completions</code></p>
        <p class="muted">Authorization 使用 <code>Bearer &lt;平台内部 API Token&gt;</code>。</p>
      </div>
    </section>

    <section id="admin">
      <div class="grid" id="adminSummary"></div>
      <div class="grid">
        <div class="panel">
          <h3>新建用户</h3>
          <label>用户名</label><input id="newUsername">
          <label>邮箱</label><input id="newEmail">
          <label>密码</label><input id="newPassword" type="password" value="change-me-123">
          <label>角色</label>
          <select id="newRole">
            <option value="student">普通学生</option>
            <option value="graduate">研究生</option>
            <option value="member">课题组成员</option>
            <option value="teacher">教师/负责人</option>
            <option value="admin">管理员</option>
          </select>
          <label>初始免费点数</label><input id="newFreePoints" type="number" value="20000">
          <button class="primary" id="createUserBtn" style="margin-top: 12px">创建</button>
        </div>
        <div class="panel">
          <h3>添加供应商 Key</h3>
          <label>供应商模板</label>
          <select id="providerPreset">
            <option value="">自定义</option>
          </select>
          <label>资源池</label>
          <select id="keyPool">
            <option value="school">学校主资源池</option>
            <option value="project">课题组资源池</option>
            <option value="contributed">学生自愿贡献备用池</option>
          </select>
          <label>供应商</label><input id="keyProvider" value="openai">
          <label>Base URL</label><input id="keyBaseUrl" value="https://api.openai.com/v1">
          <label>API Key</label><input id="keySecret" type="password">
          <label>支持模型</label><input id="keyModels" placeholder="gpt-4.1-mini,gpt-4.1">
          <button class="primary" id="createKeyBtn" style="margin-top: 12px">保存 Key</button>
        </div>
        <div class="panel">
          <h3>添加模型映射</h3>
          <label>供应商</label><input id="modelProvider" value="openai">
          <label>真实模型名</label><input id="modelName" placeholder="gpt-4.1-mini">
          <label>模型等级</label>
          <select id="modelMappedLevel">
            <option value="basic">基础模型</option>
            <option value="standard">标准模型</option>
            <option value="advanced">高级模型</option>
          </select>
          <label>上下文长度</label><input id="contextLength" type="number" value="128000">
          <button class="primary" id="createModelBtn" style="margin-top: 12px">保存模型</button>
        </div>
      </div>
      <div class="panel"><h3>用户</h3><div id="adminUsers"></div></div>
      <div class="panel" style="margin-top: 14px"><h3>模型</h3><div id="adminModels"></div></div>
      <div class="panel" style="margin-top: 14px"><h3>Key 池</h3><div id="adminKeys"></div></div>
    </section>
  </main>

  <script>
    const $ = (id) => document.getElementById(id);
    let me = null;
    let providerPresets = [];

    async function api(path, options = {}) {
      const res = await fetch(path, {
        credentials: "include",
        headers: {"Content-Type": "application/json", ...(options.headers || {})},
        ...options
      });
      const text = await res.text();
      let data = {};
      try { data = text ? JSON.parse(text) : {}; } catch (_) { data = {raw: text}; }
      if (!res.ok) throw new Error(data.error || data.message || res.statusText);
      return data;
    }

    function showTab(tab) {
      document.querySelectorAll("nav button").forEach(btn => btn.classList.toggle("active", btn.dataset.tab === tab));
      document.querySelectorAll("section").forEach(sec => sec.classList.toggle("active", sec.id === tab));
      if (tab === "usage") loadUsage();
      if (tab === "token") loadTokens();
      if (tab === "admin") loadAdmin();
    }

    function table(rows, cols) {
      if (!rows || rows.length === 0) return '<p class="muted">暂无数据</p>';
      return '<table><thead><tr>' + cols.map(c => `<th>${c[0]}</th>`).join('') + '</tr></thead><tbody>' +
        rows.map(r => '<tr>' + cols.map(c => `<td>${r[c[1]] ?? ''}</td>`).join('') + '</tr>').join('') +
        '</tbody></table>';
    }

    async function loadMe() {
      try {
        me = await api("/api/auth/me");
        $("loginView").classList.add("hidden");
        $("appView").classList.remove("hidden");
        $("userBadge").textContent = `${me.username} · ${me.role}`;
        $("adminTab").classList.toggle("hidden", me.role !== "admin");
        await Promise.all([loadWallet(), loadTokens()]);
      } catch (_) {
        $("loginView").classList.remove("hidden");
        $("appView").classList.add("hidden");
        $("userBadge").textContent = "未登录";
      }
    }

    async function loadWallet() {
      const wallet = await api("/api/v1/wallet/me", {method: "GET"});
      $("balance").textContent = wallet.balance;
      $("freePoints").textContent = wallet.free_points;
      $("projectPoints").textContent = wallet.project_points;
      $("usedPoints").textContent = wallet.total_used_points;
    }

    async function loadTokens() {
      const data = await api("/api/auth/tokens");
      $("tokenTable").innerHTML = table(data.tokens, [
        ["Token", "token_prefix"], ["名称", "token_name"], ["状态", "status"],
        ["模型", "model_scope"], ["RPM", "rate_limit_per_minute"], ["过期", "expires_at"]
      ]);
    }

    async function loadUsage() {
      const data = await api("/api/v1/usage/me");
      $("usageTable").innerHTML = table(data.records, [
        ["时间", "created_at"], ["模型", "model_name"], ["任务", "task_type"],
        ["输入", "input_tokens"], ["输出", "output_tokens"], ["点数", "points_used"], ["余额", "balance_after"]
      ]);
    }

    async function loadAdmin() {
      if (!me || me.role !== "admin") return;
      const [summary, users, models, keys, presets] = await Promise.all([
        api("/api/admin/summary"), api("/api/admin/users"), api("/api/admin/models"), api("/api/admin/keys"),
        api("/api/admin/provider-presets")
      ]);
      providerPresets = presets.provider_presets || [];
      $("providerPreset").innerHTML = '<option value="">自定义</option>' + providerPresets.map(p =>
        `<option value="${p.key}">${p.label}</option>`
      ).join("");
      $("adminSummary").innerHTML = Object.entries(summary).map(([k, v]) =>
        `<div class="panel"><div class="muted">${k}</div><div class="metric">${v}</div></div>`
      ).join("");
      $("adminUsers").innerHTML = table(users.users, [
        ["ID", "id"], ["用户名", "username"], ["角色", "role"], ["状态", "status"],
        ["免费", "free_points"], ["付费", "paid_points"], ["补贴", "subsidy_points"], ["项目", "project_points"]
      ]);
      $("adminModels").innerHTML = table(models.models, [
        ["ID", "id"], ["供应商", "provider"], ["模型", "model_name"], ["等级", "model_level"],
        ["启用", "enabled"], ["标签", "capability_tags"]
      ]);
      $("adminKeys").innerHTML = table(keys.keys, [
        ["ID", "id"], ["资源池", "resource_pool_type"], ["供应商", "provider"],
        ["Base URL", "base_url"], ["模型", "supported_models"], ["状态", "status"], ["错误", "last_error"]
      ]);
    }

    function applyProviderPreset() {
      const preset = providerPresets.find(p => p.key === $("providerPreset").value);
      if (!preset) return;
      $("keyProvider").value = preset.provider;
      $("keyBaseUrl").value = preset.base_url;
      $("keyModels").value = preset.supported_models;
      $("modelProvider").value = preset.provider;
      const standard = (preset.models || []).find(m => m.model_level === "standard") || (preset.models || [])[0];
      if (standard) {
        $("modelName").value = standard.model_name;
        $("modelMappedLevel").value = standard.model_level;
        $("contextLength").value = standard.context_length;
      }
    }

    function addMessage(role, text) {
      const div = document.createElement("div");
      div.className = "msg " + role;
      div.textContent = text;
      $("chatBox").appendChild(div);
      $("chatBox").scrollTop = $("chatBox").scrollHeight;
    }

    document.querySelectorAll("nav button").forEach(btn => btn.addEventListener("click", () => showTab(btn.dataset.tab)));
    $("refreshBtn").addEventListener("click", () => loadMe());
    $("loginBtn").addEventListener("click", async () => {
      await api("/api/auth/login", {method: "POST", body: JSON.stringify({username: $("loginUser").value, password: $("loginPass").value})});
      await loadMe();
    });
    $("logoutBtn").addEventListener("click", async () => {
      await api("/api/auth/logout", {method: "POST", body: "{}"});
      location.reload();
    });
    $("sendBtn").addEventListener("click", async () => {
      const text = $("chatInput").value.trim();
      if (!text) return;
      $("chatInput").value = "";
      addMessage("user", text);
      try {
        const data = await api("/api/web/chat", {method: "POST", body: JSON.stringify({
          model_level: $("modelLevel").value,
          task_type: $("taskType").value,
          messages: [{role: "user", content: text}]
        })});
        addMessage("assistant", data.message.content + `\n\n[扣点 ${data.usage.points_used}，余额 ${data.usage.balance_after}]`);
        await loadWallet();
      } catch (err) {
        addMessage("assistant", "请求失败：" + err.message);
      }
    });
    $("clearChatBtn").addEventListener("click", () => $("chatBox").innerHTML = "");
    $("resetTokenBtn").addEventListener("click", async () => {
      const data = await api("/api/auth/token/reset", {method: "POST", body: "{}"});
      $("newTokenLine").innerHTML = `新 Token：<code>${data.token}</code>`;
      await loadTokens();
    });
    $("createUserBtn").addEventListener("click", async () => {
      await api("/api/admin/users", {method: "POST", body: JSON.stringify({
        username: $("newUsername").value, email: $("newEmail").value, password: $("newPassword").value,
        role: $("newRole").value, free_points: Number($("newFreePoints").value || 0)
      })});
      await loadAdmin();
    });
    $("createKeyBtn").addEventListener("click", async () => {
      await api("/api/admin/keys", {method: "POST", body: JSON.stringify({
        provider_preset: $("providerPreset").value, resource_pool_type: $("keyPool").value,
        provider: $("keyProvider").value, base_url: $("keyBaseUrl").value,
        api_key: $("keySecret").value, supported_models: $("keyModels").value
      })});
      $("keySecret").value = "";
      await loadAdmin();
    });
    $("createModelBtn").addEventListener("click", async () => {
      await api("/api/admin/models", {method: "POST", body: JSON.stringify({
        provider: $("modelProvider").value, model_name: $("modelName").value,
        model_level: $("modelMappedLevel").value, context_length: Number($("contextLength").value || 32000)
      })});
      await loadAdmin();
    });
    $("providerPreset").addEventListener("change", applyProviderPreset);
    loadMe();
  </script>
</body>
</html>
"""
