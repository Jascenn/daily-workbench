/*
 * [INPUT]: 读取拼装产物 workbench.html 与 web/styles/55-memory-hub.css
 * [OUTPUT]: 用最小 DOM 桩验证总览页「AI 协作」卡片（默认脉冲 / 双栏×柔雾 / 单行×微点）
 * [POS]: scripts/tests/ 记忆中枢前端卡片回归测试（含插件启停、回执验收、多 Agent 归一、低饱和标识、总览和分析排版、令牌纪律、访客脱敏、XSS 与抽屉交互）
 * [PROTOCOL]: Update this header on change, then check AGENTS.md
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(__dirname, '../..');
const html = fs.readFileSync(path.join(root, 'workbench.html'), 'utf8');
const css = fs.readFileSync(path.join(root, 'web/styles/55-memory-hub.css'), 'utf8');

let pass = 0;
let fail = 0;
function check(name, ok, extra = '') {
  if (ok) {
    pass += 1;
    console.log(`  ✓ ${name}`);
  } else {
    fail += 1;
    console.log(`  ✗ ${name}${extra ? ' → ' + extra : ''}`);
  }
}

console.log('被测：workbench.html「AI 协作」默认脉冲 / 双栏×柔雾 / 单行×微点 DOM 桩回归');

// ── 1. 静态结构与 CSS 令牌纪律 ──
check('模板包含 #memoryHubCard 与 #memoryHubDrawerOv',
  html.includes('id="memoryHubCard"') && html.includes('id="memoryHubDrawerOv"'));
check('55-memory-hub.css 零硬编码 px 字号', !/font-size\s*:\s*\d+px/i.test(css));
check('55-memory-hub.css 零硬编码 px 圆角', !/border-radius\s*:\s*\d+px/i.test(css));
check('55-memory-hub.css 压制 .card h2 margin 并锁定 2B 双栏左柔雾作用域',
  css.includes('.mhub-card .mhub-title')
    && css.includes('.mhub-card.is-tag-soft .mhub-sp-left .mhub-tag'));
check('55-memory-hub.css 实现分区按意图显影且修复最新交接折行',
  css.includes('.mhub-top:hover .mhub-tools')
    && !css.includes('.mhub-card:hover .mhub-tools')
    && css.includes('.mhub-foot-k{flex:none;white-space:nowrap}'));
check('55-memory-hub.css 不包含重复顶层 :root / .card / .toast',
  !/^\s*:root\b/m.test(css) && !/^\s*\.card\s*\{/m.test(css) && !/^\s*\.toast\s*\{/m.test(css));

check('助手标签随卡片主题混色，交接仅标记发起者',
  css.includes('var(--mhub-id,var(--muted)) 12%,var(--card)') &&
    css.includes('.mhub-flow>.mhub-tag:first-child::before') &&
    !css.includes('--mhub-soft-'));
check('阶段数字和交接图沿用主题，失败状态保留小圆点',
  /\.mhub-stages b\{[^}]*color:var\(--ink\)/.test(css) &&
    /\.mhub-rail i\{[^}]*background:var\(--pri-600\)/.test(css) &&
    /\.tone-bad::before\{[^}]*var\(--pos\)/.test(css));

check('卡片及抽屉按钮沿用工作台系统字体和等宽数字',
  /:where\(\.mhub-card,\.mhub-drw-panel\) button\{[^}]*font:inherit;[^}]*font-variant-numeric:inherit/.test(css));
check('任务列表沿用总览 13px 常规字重，抽屉正文保留 15px',
  /\.mhub-tbl-title\{[^}]*font-size:var\(--fs-sm\);font-weight:400;line-height:1\.5/.test(css) &&
  !/\.mhub-tbl-title\{[^}]*font-size:var\(--fs-base\)/.test(css) &&
  /\.mhub-drw-text\{[^}]*font-size:var\(--fs-base\)/.test(css));
check('标题沿用总览行距，分栏标题与行动收件箱对齐',
  !/\.mhub-card \.mhub-title\{[^}]*(letter-spacing|line-height)/.test(css) &&
  /\.mhub-cap>b,[^{]*\{[^}]*font-size:var\(--fs-xs\);font-weight:700;letter-spacing:\.02em/.test(css));

// ── 2. 从拼装产物提取真实脚本段并装载 ──
const jsMatch = html.match(/const MHUB_RECEIPTS=\{[\s\S]*?const MEMORY_HUB_API="\/api\/memory-hub";[\s\S]*?globalThis\.__wbMemoryHubBound=true;\s*\}/);
check('拼装产物包含 53-memory-hub.js 逻辑块', Boolean(jsMatch));
if (!jsMatch) {
  console.log(`\n结果：${pass} 通过 / ${fail} 失败`);
  process.exit(1);
}

function makeEl(id) {
  const classes = new Set();
  const attrs = {};
  return {
    id,
    innerHTML: '',
    textContent: '',
    classList: {
      add: (...cs) => cs.forEach(c => classes.add(c)),
      remove: (...cs) => cs.forEach(c => classes.delete(c)),
      toggle: (c, force) => {
        if (force === undefined) {
          if (classes.has(c)) classes.delete(c);
          else classes.add(c);
        } else if (force) classes.add(c);
        else classes.delete(c);
      },
      contains: c => classes.has(c),
    },
    setAttribute: (k, v) => { attrs[k] = String(v); },
    getAttribute: k => attrs[k],
    focus: () => {},
  };
}

const els = {
  memoryHubCard: makeEl('memoryHubCard'),
  memoryHubDrawerOv: makeEl('memoryHubDrawerOv'),
  memoryHubDrawerEyebrow: makeEl('memoryHubDrawerEyebrow'),
  memoryHubDrawerTitle: makeEl('memoryHubDrawerTitle'),
  memoryHubDrawerBody: makeEl('memoryHubDrawerBody'),
  memoryHubDrawerId: makeEl('memoryHubDrawerId'),
  memoryHubDrawerCopyPrompt: makeEl('memoryHubDrawerCopyPrompt'),
  memoryHubDrawerClose: makeEl('memoryHubDrawerClose'),
};

const esc = s => String(s ?? '').replace(/[&<>"']/g, m => ({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;' }[m]));
let mockGuest = false;
let mockServed = true;
let mockAuthed = true;
let mockFetchImpl = async () => ({ ok: true, status: 200, json: async () => ({ ok: true, configured: false, tasks: [], handoffs: [] }) });
const storage = new Map();
const localStorageStub = {
  getItem: k => (storage.has(k) ? storage.get(k) : null),
  setItem: (k, v) => { storage.set(k, String(v)); },
};
const docStub = {
  getElementById: id => els[id] || null,
  addEventListener: () => {},
};

const lifecycle = html.match(/const wbCollab=\(\(\)=>\{[\s\S]*?\n\}\)\(\);/)[0];
const runner = new Function(
  '$', 'esc', 'notify', 'hasAuth', 'getGuest', 'getServed', 'fetch', 'document', 'navigator', 'localStorage',
  `
  let guest = false, SERVED = true;
  const syncEnv = () => { guest = getGuest(); SERVED = getServed(); };
  ${lifecycle}
  const flags={"ai-collab":true,"ai-collab-receipts":true,"ai-collab-analysis":true};
  const pkg={agents:{"grok":"grok-bot","grokbot":"grok-bot","today-ai":"todayai","open-claw":"openclaw","claude-code":"claude","claudecode":"claude","agy":"antigravity"},
    modules:["receipts","analysis"],preview:{tasks:3,handoffs:2,rework:3},analysis:["stages","handoffs","trend"]};
  wbCollab.configure({flags,package:pkg,generation:1});
  ${jsMatch[0]}
  return {
    async load(force){ syncEnv(); return loadMemoryHub(force); },
    render(){ syncEnv(); return renderMemoryHub(); },
    setView(mode){ syncEnv(); return mhubSetViewMode(mode); },
    expandFromPulse(){ syncEnv(); return mhubExpandFromPulse(); },
    setFilter(agent){ syncEnv(); return mhubSetAgentFilter(agent); },
    toggleCollapse(){ syncEnv(); return mhubToggleCollapse(); },
    toggleHandoffs(){ syncEnv(); mhubHoExpanded = !mhubHoExpanded; return renderMemoryHub(); },
    openDrawer(kind, id){ syncEnv(); return openMemoryHubDrawer(kind, id); },
    closeDrawer(){ syncEnv(); return closeMemoryHubDrawer(); },
    configure(changes,options={}){wbCollab.configure({flags:{...flags,...changes},package:{...pkg,...options},generation:2});resetMemoryHub();},
    classify: mhubReceipt,
    prompt: mhubBuildTaskPrompt,
    receipt: mhubFilterReceipt,
    analysis: mhubAnalysis,
    daily: mhubDaily,
    getView(){ return mhubViewMode; },
    reset(){
      memoryHubData = null;
      memoryHubStatus = "idle";
      memoryHubError = "";
      mhubViewMode = "pulse";
      mhubLastOpenView = "split";
      mhubCollapsed = false;
      mhubAgentFilter = "all";
      mhubTblExpanded = false;
      mhubHoExpanded = false;
      mhubDrawerKind = "";
      mhubReceiptFilter = "";
      mhubAnalysisOpen = false;
      mhubDrawerId = "";
      closeMemoryHubDrawer();
    }
  };
  `
);

const api = runner(
  id => els[id] || null,
  esc,
  () => {},
  () => mockAuthed,
  () => mockGuest,
  () => mockServed,
  (...a) => mockFetchImpl(...a),
  docStub,
  { clipboard: { writeText: async () => {} } },
  localStorageStub
);

// 2.1 访客 / 离线 / 未配置态
let fetchCount = 0;
mockFetchImpl = async () => { fetchCount += 1; return { ok: true, status: 200, json: async () => ({}) }; };
els.memoryHubDrawerOv.classList.add('show');
mockGuest = true;
await api.load(false);
check('访客模式不发请求、显示脱敏文案并自动关闭抽屉',
  fetchCount === 0
    && els.memoryHubCard.innerHTML.includes('访客脱敏')
    && els.memoryHubCard.innerHTML.includes('访客模式下不读取')
    && !els.memoryHubDrawerOv.classList.contains('show'));

mockGuest = false;
mockServed = false;
api.reset();
await api.load(false);
check('离线模式显示离线提示且不发请求',
  fetchCount === 0 && els.memoryHubCard.innerHTML.includes('离线兜底页'));

mockServed = true;
api.reset();
mockFetchImpl = async () => ({
  ok: true,
  status: 200,
  json: async () => ({ ok: true, configured: false, tasks: [], handoffs: [], counts: { active: 0, total: 0, handoffs: 0 } }),
});
await api.load(false);
check('未配置态温和提示且不报异常',
  els.memoryHubCard.innerHTML.includes('未配置') && els.memoryHubCard.innerHTML.includes('AGENT_MEMORY_HUB_URL'));

// 2.2 默认「脉冲」（有待办仅露待办行 + 微点字标 + 顶栏无独立柔雾开关）
api.reset();
const nowIso = new Date().toISOString();
mockFetchImpl = async () => ({
  ok: true,
  status: 200,
  json: async () => ({
    ok: true,
    configured: true,
    fetchedAt: nowIso,
    counts: { open: 2, claimed: 0, done: 1, active: 2, total: 3, handoffs: 3 },
    tasks: [
      { id: 'task_done_1', title: '已完成重构任务', detail: '[Fact] 旧详情', result: 'PR #102 已合并', assignee: 'muse', createdBy: 'antigravity', status: 'done', createdAt: '2026-12-22T06:00:00Z', updatedAt: '2026-12-22T08:09:00Z' },
      { id: 'task_dup_1', title: 'CI 补齐 <img src=x onerror=alert(1)> 检查', detail: '[Proposal] 增加 i18n:check 步骤', assignee: 'codex', createdBy: 'muse', status: 'open', createdAt: nowIso, updatedAt: nowIso },
      { id: 'task_dup_2', title: 'CI 补齐 <img src=x onerror=alert(1)> 检查', detail: '与上条同标题', assignee: 'codex', createdBy: 'muse', status: 'open', createdAt: nowIso, updatedAt: nowIso },
    ],
    handoffs: [
      { id: 'hand_1', fromAgent: 'muse', toAgent: 'codex', summary: '交接摘要 <script>bad()</script>', refs: 'verify.yml · PR #102', createdAt: '2026-12-22T08:12:00Z' },
      { id: 'hand_2', fromAgent: 'antigravity', toAgent: 'muse', summary: '历史交接记录', refs: 'PR #99', createdAt: '2026-12-22T06:51:00Z' },
      { id: 'hand_3', fromAgent: 'codex', toAgent: 'muse', summary: '更早交接记录', refs: 'PR #95', createdAt: '2026-12-21T06:51:00Z' },
    ],
  }),
});
await api.load(false);
const pulseOpenHtml = els.memoryHubCard.innerHTML;
check('默认进入「脉冲 + 微点」且有待办时仅露待办行',
  api.getView() === 'pulse'
    && els.memoryHubCard.classList.contains('is-tag-dot')
    && pulseOpenHtml.includes('task_dup_1')
    && !pulseOpenHtml.includes('task_done_1')
    && !pulseOpenHtml.includes('data-mhub-tag-style')
    && pulseOpenHtml.includes('查看全部 (3)'));
check('自动识别同标题疑似重复并严格转义 XSS',
  pulseOpenHtml.includes('疑似重复 2')
    && !pulseOpenHtml.includes('<img src=x') && pulseOpenHtml.includes('&lt;img src=x'));

// 2.3 从脉冲展开进入「双栏」且自动绑定「柔雾无框标签」
api.expandFromPulse();
const splitHtml = els.memoryHubCard.innerHTML;
check('脉冲展开默认进入「双栏」并自动开启 is-tag-soft 柔雾标签',
  api.getView() === 'split'
    && els.memoryHubCard.classList.contains('is-tag-soft')
    && !els.memoryHubCard.classList.contains('is-tag-dot')
    && splitHtml.includes('mhub-split')
    && splitHtml.includes('mhub-sp-row')
    && splitHtml.includes('mhub-sp-ho')
    && !splitHtml.includes('mhub-foot'));

// 2.4 打开右侧抽屉同步双栏柔雾风格
api.openDrawer('task', 'task_dup_1');
check('打开任务抽屉并同步双栏柔雾标签风格与编号',
  els.memoryHubDrawerOv.classList.contains('show')
    && els.memoryHubDrawerOv.classList.contains('is-tag-soft')
    && els.memoryHubDrawerId.textContent === 'task_dup_1'
    && els.memoryHubDrawerCopyPrompt.textContent === '复制催办指令');
api.openDrawer('handoff', 'hand_1');
check('打开交接抽屉显示引用并转义 XSS',
  els.memoryHubDrawerTitle.textContent === '交接详情'
    && els.memoryHubDrawerBody.innerHTML.includes('verify.yml')
    && !els.memoryHubDrawerBody.innerHTML.includes('<script>bad()'));
api.closeDrawer();
check('关闭抽屉重置状态',
  !els.memoryHubDrawerOv.classList.contains('show')
    && els.memoryHubDrawerOv.getAttribute('aria-hidden') === 'true');

// 2.5 切到「单行」自动切回「微点纯字标」
api.setView('single');
const singleHtml = els.memoryHubCard.innerHTML;
check('切到「单行」自动切回 is-tag-dot 微点字标且无双行副标题',
  els.memoryHubCard.classList.contains('is-tag-dot')
    && !els.memoryHubCard.classList.contains('is-tag-soft')
    && singleHtml.includes('mhub-tbl-row')
    && !singleHtml.includes('mhub-tbl-sub')
    && singleHtml.indexOf('task_dup_1') < singleHtml.indexOf('task_done_1'));
check('单行轻尾注默认收起交接抽屉（带 hidden）',
  singleHtml.includes('最新交接')
    && singleHtml.includes('id="memoryHubHoDrawer" hidden')
    && singleHtml.includes('全部交接 (3)'));
api.toggleHandoffs();
check('展开交接抽屉后移除 hidden 并显示历史交接',
  !els.memoryHubCard.innerHTML.includes('id="memoryHubHoDrawer" hidden')
    && els.memoryHubCard.innerHTML.includes('历史交接记录'));
api.toggleCollapse();
check('整卡收起后彻底隐藏主体与尾注',
  els.memoryHubCard.classList.contains('is-collapsed')
    && !els.memoryHubCard.innerHTML.includes('mhub-table')
    && !els.memoryHubCard.innerHTML.includes('mhub-foot'));

// 2.6 已清零态下默认「脉冲」1 行白条
api.reset();
mockFetchImpl = async () => ({
  ok: true,
  status: 200,
  json: async () => ({
    ok: true,
    configured: true,
    fetchedAt: nowIso,
    counts: { open: 0, claimed: 0, done: 1, active: 0, total: 1, handoffs: 1 },
    tasks: [
      { id: 'task_clear_1', title: '已全部收尾', detail: '', result: '核验通过', phase: 'completed', evidence: '回读一致', assignee: 'muse', createdBy: 'antigravity', status: 'done', createdAt: nowIso, updatedAt: nowIso },
    ],
    handoffs: [
      { id: 'hand_c1', fromAgent: 'antigravity', toAgent: 'codex', summary: '已全部闭环', refs: 'PR #115', createdAt: nowIso },
    ],
  }),
});
await api.load(false);
check('已清零态下默认「脉冲」压成 1 行白条（带 is-pulse-bar）',
  els.memoryHubCard.classList.contains('is-pulse-bar')
    && els.memoryHubCard.innerHTML.includes('mhub-pulse-bar')
    && els.memoryHubCard.innerHTML.includes('已清零')
    && els.memoryHubCard.innerHTML.includes('展开 (1)'));

// 2.7 多 Agent 扩展性：Grok Bot / TodayAI / OpenClaw / 别名归一 / 哈希双色板
api.reset();
mockFetchImpl = async () => ({
  ok: true,
  status: 200,
  json: async () => ({
    ok: true,
    configured: true,
    fetchedAt: nowIso,
    counts: { open: 5, claimed: 0, done: 1, active: 5, total: 6, handoffs: 0 },
    tasks: [
      { id: 't_gb1', title: 'Grok 任务 A', detail: '', result: '', assignee: 'grok bot', status: 'open', createdAt: nowIso, updatedAt: nowIso },
      { id: 't_gb2', title: 'Grok 任务 B', detail: '', result: '', assignee: 'grok_bot', status: 'open', createdAt: nowIso, updatedAt: nowIso },
      { id: 't_td', title: 'TodayAI 任务', detail: '', result: '', assignee: 'todayai', status: 'open', createdAt: nowIso, updatedAt: nowIso },
      { id: 't_oc', title: 'OpenClaw 任务', detail: '', result: '', assignee: 'openclaw', status: 'open', createdAt: nowIso, updatedAt: nowIso },
      { id: 't_cx', title: 'Codex 任务', detail: '', result: '', assignee: 'codex', status: 'open', createdAt: nowIso, updatedAt: nowIso },
      { id: 't_hm', title: 'Hermes 任务', detail: '', result: '', assignee: 'hermes', status: 'done', createdAt: nowIso, updatedAt: nowIso },
    ],
    handoffs: [],
  }),
});
await api.load(false);
api.setView('split');
const multiHtml = els.memoryHubCard.innerHTML;
check('双栏柔雾支持 Grok Bot / TodayAI / OpenClaw 并归一化别名',
  els.memoryHubCard.classList.contains('is-tag-soft')
    && multiHtml.includes('mhub-tag-grok-bot')
    && multiHtml.includes('Grok Bot')
    && multiHtml.includes('mhub-tag-todayai')
    && multiHtml.includes('TodayAI')
    && multiHtml.includes('mhub-tag-openclaw')
    && multiHtml.includes('OpenClaw'));
api.setFilter('grok-bot');
check('筛选 grok-bot 同时命中 grok bot 与 grok_bot 并轻显「仅看 Grok Bot」',
  els.memoryHubCard.innerHTML.includes('仅看 Grok Bot')
    && els.memoryHubCard.innerHTML.includes('Grok 任务 A')
    && els.memoryHubCard.innerHTML.includes('Grok 任务 B')
    && !els.memoryHubCard.innerHTML.includes('TodayAI 任务'));
api.setFilter('hermes');
check('未知 Hermes 自动美化名称并分配稳定哈希色板 mhub-tag-p*',
  /mhub-tag-p[0-5]/.test(els.memoryHubCard.innerHTML)
    && els.memoryHubCard.innerHTML.includes('Hermes'));

// 原始结单只表示已写回，可靠的证据还需要验收阶段。
api.reset();
const old = {id:"old",status:"done",title:"旧结单",result:"已完成",assignee:"codex"};
const failure = {...old,id:"failed",result:"hub-watcher 自动执行失败（codex）：\n找不到命令，未执行。"};
const duplicate = {...old,id:"dup",result:"为 task_ab12 的重复派单，已由原单承接"};
check("旧结单、自报完成和证据不足均不算验收", [old,{...old,phase:"verified"},{...old,result:"核验通过"}].every(t=>api.classify(t)==="review"));
check("历史执行失败和两种明确重复单", api.classify(failure)==="failed" && api.classify(duplicate)==="duplicate"
  && api.classify({...old,result:"重复单作废：详情为空"})==="duplicate");
check("不会把普通故障描述当成失败或重复单",api.classify({...old,result:"已修复失败、重复派单问题"})==="review");
check("未知阶段不触发催办",api.classify({...old,phase:"future"})==="unknown" && !api.prompt({...old,phase:"future"}).includes("认领并处理"));
check("失败回执复制时不再写已交付", api.prompt(failure).includes("执行失败") && !api.prompt(failure).includes("已交付"));
mockFetchImpl=async()=>({ok:true,json:async()=>({ok:true,configured:true,handoffs:[],tasks:[failure,duplicate,old]})});
await api.load(false);
check("旧记录仅显示回执统计，不声称已清零",els.memoryHubCard.innerHTML.includes("1 执行失败") && els.memoryHubCard.innerHTML.includes("1 待核验") && !els.memoryHubCard.innerHTML.includes("已清零"));
api.receipt("failed");
check("点状态可从脉冲筛出失败项",api.getView()==="split" && els.memoryHubCard.innerHTML.includes('data-mhub-open-id="failed"') && !els.memoryHubCard.innerHTML.includes('data-mhub-open-id="dup"'));
api.openDrawer("task","failed");
check("抽屉展示失败原因与缺测状态",els.memoryHubDrawerBody.innerHTML.includes("找不到命令") && els.memoryHubDrawerBody.innerHTML.includes("未上报") && els.memoryHubDrawerCopyPrompt.textContent==="复制回执");
api.receipt("");
api.setView("single");
check("单行完整展示三类回执",["failed","dup","old"].every(id=>els.memoryHubCard.innerHTML.includes('data-mhub-open-id="'+id+'"')));
api.reset();
mockFetchImpl=async()=>({ok:true,json:async()=>({ok:true,configured:true,handoffs:[],tasks:[
  {...old,id:"a",status:"open"},{...old,id:"b",assignee:"muse",status:"open"},
  {...old,id:"c",phase:"verified",evidence:"回读 <test>",retryHistory:[{reason:"<b>改动</b>"}],retryCount:1,humanInterventions:0}
]})});
await api.load(false);
check("同名不同执行者不误报重复",!els.memoryHubCard.innerHTML.includes("疑似重复"));
api.openDrawer("task","c");
check("真实重试和干预零次可见，证据和重试文字转义",["1 次","0 次","&lt;test&gt;","&lt;b&gt;"].every(t=>els.memoryHubDrawerBody.innerHTML.includes(t)));

// 按快照统计。跨日、无样本、部分上报、重复单均单独验证。
const stamp="2026-12-24T16:03:00Z";
const settled={...old,phase:"verified",evidence:"回读一致",verifiedAt:stamp,updatedAt:"2026-12-23T03:00:00Z"};
const failed={...failure,updatedAt:stamp};
const days=api.daily([settled,failed,{...duplicate,updatedAt:stamp}],stamp);
check("北京时间跨日，验收日优先，明确重复单不计分母",days.length===7 && days[6].date==="2026-12-25" && days[6].rate===50 && days[6].pass===1 && days[6].fail===1);
check("有失败可显示零，无结单不填零",api.daily([failed],stamp)[6].rate===0 && days.slice(0,6).every(d=>d.rate===null));
check("当日有待核验或未知项不显示成功率",["done","future"].every(status=>api.daily([settled,{...old,status,updatedAt:stamp}],stamp)[6].rate===null));
const metrics=api.analysis([old,{...settled,retryCount:0,humanInterventions:2}],[
  {fromAgent:"Claude Code",toAgent:"codex"},{fromAgent:"claude",toAgent:"Codex"},{fromAgent:"<img>",toAgent:"all"}
]);
check("仅汇总明确上报的指标，显示覆盖范围",metrics.includes("人工介入 · 2 次（1/2 单上报）") && metrics.includes("重试记录 · 0 次（1/2 单上报）"));
check("缺失指标显示未上报", (api.analysis([old],[]).match(/未上报/g)||[]).length===2);
check("同向交接归一并转义陌生名称",(metrics.match(/class="mhub-edge"/g)||[]).length===2 && metrics.includes("<b>2 次</b>") && metrics.includes("&lt;img&gt;") && !metrics.includes("<img>"));

let release,waiting;
mockFetchImpl=(_,options)=>new Promise(resolve=>{release=resolve;waiting=options.signal;});
const loading=api.load(false);
api.configure({"ai-collab":false});
release({ok:true,json:async()=>({ok:true,tasks:[old]})});
await loading;
check("关闭插件取消读取，迟到响应不能重建卡片",waiting.aborted&&els.memoryHubCard.hidden&&!els.memoryHubCard.innerHTML);
mockFetchImpl=async()=>({ok:true,json:async()=>({ok:true,tasks:[old]})});
api.configure({"ai-collab-receipts":false});
await api.load(false);
check("单开分析只显示汇总",!els.memoryHubCard.hidden&&els.memoryHubCard.innerHTML.includes("近 7 日成功率")&&!els.memoryHubCard.innerHTML.includes("data-mhub-open-id"));
api.configure({"ai-collab-analysis":false});
await api.load(false);
check("单开回执隐藏分析",!els.memoryHubCard.hidden&&!els.memoryHubCard.innerHTML.includes("data-mhub-analysis"));
api.configure({},{agents:{assistant:"codex"},analysis:["handoffs","stages"]});
const custom=api.analysis([],[{fromAgent:"assistant",toAgent:"claude"}]);
check("独立包决定分析顺序、启用栏目与别名",custom.indexOf("交接关系")<custom.indexOf("任务流程")&&custom.includes("Codex")&&!custom.includes("近 7 日成功率"));
console.log(`\n结果：${pass} 通过 / ${fail} 失败`);
process.exit(fail ? 1 : 0);
