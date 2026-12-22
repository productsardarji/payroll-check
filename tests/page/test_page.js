// Offline test of index.html: jsdom for the page, Python DuckDB for the SQL (DuckDB-WASM needs a real browser).
//   pip install -r requirements.txt
//   cd tests/page && npm install jsdom@24 && node test_page.js
// It also checks parity: the page's forecast and backtest/backtest.sql give the same daily balances
// on the page's own sample data, for both rules versions.
const fs = require('fs'), path = require('path'), {spawn, execFileSync} = require('child_process'), readline = require('readline');
const {JSDOM} = require('jsdom');
const ROOT = path.resolve(process.argv[2] || path.join(__dirname, '..', '..'));
const py = spawn('python3', [path.join(__dirname, 'bridge.py')]);
const pending = new Map(); let nid = 0;
readline.createInterface({input: py.stdout}).on('line', l => { const m = JSON.parse(l); const p = pending.get(m.id); pending.delete(m.id); m.err ? p.rej(new Error(m.err)) : p.res(m.ok); });
const call = msg => new Promise((res, rej) => { const id = ++nid; pending.set(id, {res, rej}); py.stdin.write(JSON.stringify({...msg, id}) + '\n'); });
const registered = {};
const wrap = rows => ({toArray: () => rows.map(o => ({toJSON: () => ({...o})}))});
const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8').replace('<script type="module">', '<script>');
const errors = [];
const dom = new JSDOM(html, {runScripts: 'dangerously', url: 'http://localhost/payroll-check/', pretendToBeVisual: true,
  beforeParse(w) {
    w.__PC_TEST_DB__ = {version: 'v-test (Python DuckDB bridge)',
      register: (name, text) => { registered[name] = text; return call({op: 'register', name, text}); },
      connect: async () => { const conn = await call({op: 'connect'}); return {query: async sql => wrap(await call({op: 'query', conn, sql}))}; }};
    w.fetch = async f => {
      const p = path.join(ROOT, String(f).replace(/^https?:\/\/[^/]+\/payroll-check\//, ''));
      if (!fs.existsSync(p)) return {ok: false, status: 404, text: async () => '', json: async () => ({})};
      const t = fs.readFileSync(p, 'utf8');
      return {ok: true, status: 200, text: async () => t, json: async () => JSON.parse(t)};
    };
    w.ResizeObserver = class { observe() {} };
    w.scrollTo = () => {};
    w.console.error = (...a) => errors.push(a.map(String).join(' '));
  }});
const w = dom.window, $ = s => w.document.querySelector(s), $$ = s => [...w.document.querySelectorAll(s)];
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function until(f, ms = 120000) { const t = Date.now(); while (!f()) { if (Date.now() - t > ms) throw new Error('timeout'); await sleep(50); } }
let ok = 0, bad = 0;
const check = (name, cond, detail = '') => { cond ? ok++ : bad++; console.log(`${cond ? 'pass' : 'FAIL'}  ${name}${detail ? '  (' + detail + ')' : ''}`); };
async function settle() { const n = w.__PC_RUNS__ || 0; await until(() => (w.__PC_RUNS__ || 0) > n); await sleep(50); }
const setRules = async v => { $('#rules').value = v; $('#rules').dispatchEvent(new w.Event('change')); await settle(); };
const parity = rules => {
  const L = w.__PC_LAST__;
  const out = execFileSync('python3', [path.join(__dirname, 'parity.py')], {input: JSON.stringify({
    raw: registered['raw.csv'], paid: registered['paid.csv'], inv: registered['inv.csv'],
    as_of: L.record.as_of, balance: +$('#bal').value, rules}), cwd: ROOT}).toString();
  const want = JSON.parse(out), got = L.fin.days.slice(1).map(d => Math.round(d.balance * 100) / 100);
  const worst = Math.max(...want.map((v, i) => Math.abs(v - got[i])));
  return {same: want.length === 30 && got.length === 30 && worst < 0.01, worst};
};
(async () => {
  try {
    await until(() => (w.__PC_RUNS__ || 0) > 0 || /couldn|wrong/.test($('#answer').textContent));
    await sleep(100);
    check('page loads with no error', !errors.length && !/wrong|couldn/.test($('#answer').textContent), errors.join(' | ') || $('#answer').textContent);
    check('rules_v2 is the default', $('#rules').value === 'v2' && w.__PC_LAST__.record.rules_version === 'rules_v2');
    check('demo answer is "Yes, but tight"', /^Yes, but tight\./.test($('#answer').textContent), $('#answer').textContent);
    const recText = $('#rec').textContent;
    check('rules_v2 finds Gusto payroll every 14 days, shown without the reference number', /Gusto payroll\s*Payroll\s*14/.test(recText) && !/Gusto payroll \d/.test(recText), recText.slice(0, 120));
    check('raw bank rows carry a new reference number each pay run', /Gusto payroll \d{6}/.test(registered['raw.csv'] || '') && new Set((registered['raw.csv'].match(/Gusto payroll \d{6}/g) || [])).size >= 4);
    const lowV2 = w.__PC_LAST__.finLow;
    const p2 = parity('v2');
    check('parity: page forecast = backtest/backtest.sql forecast (rules_v2)', p2.same, `worst gap $${p2.worst}`);

    await setRules('v1');
    check('rules_v1 misses payroll and wrongly says Sam is fine', /^Yes\. You stay above/.test($('#answer').textContent) && !/Payroll/.test($('#rec').textContent), $('#answer').textContent);
    check('rules_v1 headline low is higher (too rosy)', w.__PC_LAST__.finLow > lowV2 + 10000, `${Math.round(w.__PC_LAST__.finLow)} vs ${Math.round(lowV2)}`);
    check('decision record says rules_v1', w.__PC_LAST__.record.rules_version === 'rules_v1');
    const p1 = parity('v1');
    check('parity: page forecast = backtest/backtest.sql forecast (rules_v1)', p1.same, `worst gap $${p1.worst}`);
    await setRules('v2');
    check('back to rules_v2: tight again', /^Yes, but tight\./.test($('#answer').textContent));

    // the journeys still work end to end
    check("Sam's nudge mentions payroll", /payroll on .* leaves you below your cushion/.test($('#jStage').textContent), $('#jStage').textContent.slice(0, 120));

    // the v2 change in Sam's owner view
    const stepBtn = k => $(`#jSteps [data-step="${k}"]`);
    stepBtn(1).click(); await sleep(300);
    check("Sam's answer points to what's new in v2", /New in v2/.test($('#jStage').textContent) && !!$('#jStage [data-act="go-owner-2"]'));
    $('#jStage [data-act="go-owner-2"]').click(); await until(() => /how we found your payroll/.test($('#jStage').textContent), 5000);
    const why = $('#jStage').textContent;
    check("Why step shows two real payroll lines with different numbers", (why.match(/Gusto payroll \d{6}/g) || []).length >= 2 && new Set(why.match(/Gusto payroll \d{6}/g)).size >= 2, why.slice(0, 200));
    $('#jStage [data-act="try-v1"]').click(); await settle(); await sleep(200);
    check('"See what v1 would have said" shows the calm, wrong answer with a v1 banner', $('#rules').value === 'v1' && /You’re covered/.test($('#jStage').textContent) && /old version \(v1\)/.test($('#jStage').textContent) && /^Yes\. You stay above/.test($('#answer').textContent), $('#jStage').textContent.slice(0, 160));
    stepBtn(2).click(); await sleep(300);
    check('in v1, the Why step explains the missed payroll', /What v1 saw/.test($('#jStage').textContent) && /No payroll in the next 30 days/.test($('#jStage').textContent));
    $('#jStage [data-act="back-v2"]').click(); await settle(); await sleep(200);
    check('"Back to v2" restores the tight answer and the v2 tile', $('#rules').value === 'v2' && /Money goes out before it comes in/.test($('#jStage').textContent) && /how we found your payroll/.test($('#jStage').textContent) && /^Yes, but tight\./.test($('#answer').textContent));
    stepBtn(0).click(); await sleep(200);

    // in-page evals
    $('#runEvals').click();
    await until(() => /passed/.test($('#evalsum').textContent) || /stopped/.test($('#evalsum').textContent));
    const m = $('#evalsum').textContent.match(/(\d+) of (\d+) passed/);
    check('all in-page evals pass', m && m[1] === m[2] && +m[2] === 13, $('#evalsum').textContent);
    const fails = $$('#evals tbody tr').filter(r => /Fail/.test(r.textContent)).map(r => r.cells[0].textContent);
    if (fails.length) console.log('   failing:', fails.join(' | '));
    check('the payroll-reference eval is listed and passes', $$('#evals tbody tr').some(r => /reference number/.test(r.cells[0].textContent) && /Pass/.test(r.textContent)));
    check('settings restored after evals', $('#rules').value === 'v2' && /^Yes, but tight\./.test($('#answer').textContent));

    // scorecard
    await until(() => $$('#score tbody tr').length > 0);
    const res = JSON.parse(fs.readFileSync(path.join(ROOT, 'metrics', 'results.json'), 'utf8'));
    const v2 = res.scorecard.find(r => r.method === 'v2');
    check('scorecard loads 4 rows from metrics/results.json', $$('#score tbody tr').length === 4);
    check('scorecard shows rules_v2 surprise overdrafts', $$('#score tbody tr').some(r => /rules_v2/.test(r.cells[0].textContent) && r.cells[1].textContent === String(v2.surprise_overdrafts_per_100_bm)));
    check('miss causes listed', $$('#scoreMiss tbody tr').length >= 5);
    $('#runBacktest').click();
    await until(() => /Same numbers|Differs|stopped/.test($('#scoreNote').textContent), 300000);
    check('backtest re-run in the page matches metrics/results.json', /Same numbers/.test($('#scoreNote').textContent), $('#scoreNote').textContent);
    $('#buf').dispatchEvent(new w.Event('input')); await settle();
    check("the backtest runs on its own connection and leaves the page's tables alone", /^Yes, but tight\./.test($('#answer').textContent) && /Gusto payroll/.test($('#rec').textContent), $('#answer').textContent);
    check('no console errors', !errors.length, errors.join(' | '));
  } catch (e) { bad++; console.log('FAIL  test crashed: ' + e.message); }
  console.log(`\n${ok} passed, ${bad} failed`);
  py.kill(); process.exit(bad ? 1 : 0);
})();
