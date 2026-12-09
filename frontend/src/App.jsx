import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";

async function api(path, opts) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.summary || data.detail || res.statusText);
  return data;
}

const SampleCtx = createContext({ sampleId: "alpha", setSampleId: () => {} });

const NAV = [
  ["/", "样本目录"],
  ["/static", "静态扫读"],
  ["/dynamic", "动态调试迹"],
  ["/payload", "荷载还原"],
  ["/keypoints", "关键点对读"],
  ["/memslice", "内存切片"],
  ["/suite", "抽取合取"],
  ["/keyclash", "撞名对拍"],
  ["/dial", "裁决选择"],
  ["/contrast", "失败对照"],
];

function Board({ title, data, err, busy, onRefresh, extra }) {
  return (
    <section className="board">
      <div className="toolbar">
        {onRefresh && (
          <button type="button" disabled={busy} onClick={onRefresh}>
            {busy ? "处理中…" : "刷新"}
          </button>
        )}
        {extra}
      </div>
      {err && <p className="err">{err}</p>}
      {data?.ok === true && <span className="badge ok">通过</span>}
      {data?.ok === false && <span className="badge bad">未通过</span>}
      {data?.static_failed === true && (
        <span className="badge ok" style={{ marginLeft: 8 }}>
          静态失败面成立
        </span>
      )}
      <h2 style={{ fontFamily: "var(--font-display)", margin: "0.6rem 0 0.4rem" }}>{data?.title || title}</h2>
      <p className="summary">{data?.summary || (busy ? "读取中…" : "暂无数据")}</p>
      {!!data?.lines?.length && (
        <ul className="lines">
          {data.lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ul>
      )}
      {data?.report && <div className="report">{data.report}</div>}
      {data?.table?.headers && (
        <table>
          <thead>
            <tr>
              {data.table.headers.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(data.table.rows || []).map((row, i) => (
              <tr key={i}>
                {row.map((cell, j) => (
                  <td key={j}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function useUi(path, deps = []) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    setBusy(true);
    setErr("");
    try {
      const d = await api(path);
      setData(d);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }, [path]);
  useEffect(() => {
    load();
  }, [load, ...deps]);
  return { data, err, busy, load };
}

function SamplesPage() {
  const { data, err, busy, load } = useUi("/api/samples");
  return (
    <Board
      title="样本目录"
      data={data}
      err={err}
      busy={busy}
      onRefresh={load}
      extra={
        <button
          type="button"
          onClick={async () => {
            await api("/api/rebuild", { method: "POST", body: "{}" });
            load();
          }}
        >
          重新编译样本
        </button>
      }
    />
  );
}

function SamplePage({ endpoint, title }) {
  const { sampleId } = useContext(SampleCtx);
  const { data, err, busy, load } = useUi(`${endpoint}?sample_id=${sampleId}`, [sampleId]);
  return <Board title={title} data={data} err={err} busy={busy} onRefresh={load} />;
}


function DialPage() {
  const { data, err, busy, load } = useUi("/api/dial");
  const arms = (data?.table?.rows || []).map((r) => r[0]);
  async function pick(arm) {
    await api("/api/dial", { method: "POST", body: JSON.stringify({ arm }) });
    load();
  }
  return (
    <Board
      title="裁决选择"
      data={data}
      err={err}
      busy={busy}
      onRefresh={load}
      extra={
        <>
          {arms.map((arm) => (
            <button key={arm} type="button" disabled={busy} onClick={() => pick(arm)}>
              选用 {arm}
            </button>
          ))}
          <button type="button" disabled={busy} onClick={() => pick(null)}>
            清空
          </button>
        </>
      }
    />
  );
}

function SuitePage() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function run() {
    setBusy(true);
    setErr("");
    try {
      const d = await api("/api/suite", { method: "POST", body: "{}" });
      setData(d);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Board
      title="抽取合取"
      data={data}
      err={err}
      busy={busy}
      onRefresh={run}
      extra={
        <button type="button" disabled={busy} onClick={run}>
          跑合取
        </button>
      }
    />
  );
}

const CLASH_SAMPLES = ["clash_a", "clash_b"];

function KeyclashPage() {
  const [duel, setDuel] = useState(null);
  const [duelErr, setDuelErr] = useState("");
  const [duelBusy, setDuelBusy] = useState(false);
  const [dialRows, setDialRows] = useState([]);
  const [batch, setBatch] = useState(null);
  const [batchErr, setBatchErr] = useState("");
  const [batchBusy, setBatchBusy] = useState(false);
  const [pages, setPages] = useState({});
  const [pagesErr, setPagesErr] = useState("");

  const loadDuel = useCallback(async () => {
    setDuelBusy(true);
    setDuelErr("");
    try {
      setDuel(await api("/api/keyclash/crosscheck?rounds=3"));
    } catch (e) {
      setDuelErr(String(e.message || e));
    } finally {
      setDuelBusy(false);
    }
  }, []);

  const loadDial = useCallback(async () => {
    try {
      const d = await api("/api/dial");
      setDialRows(d?.table?.rows || []);
    } catch {
      /* 裁决面未就绪时仍允许页面展示对拍报表 */
    }
  }, []);

  const loadBatch = useCallback(async () => {
    setBatchBusy(true);
    setBatchErr("");
    try {
      setBatch(await api("/api/keyclash/batch?batch_id=keyclash"));
    } catch (e) {
      setBatchErr(String(e.message || e));
    } finally {
      setBatchBusy(false);
    }
  }, []);

  const loadPages = useCallback(async () => {
    setPagesErr("");
    try {
      const entries = await Promise.all(
        CLASH_SAMPLES.map(async (sid) => [sid, await api(`/api/keypoints?sample_id=${sid}`)]),
      );
      setPages(Object.fromEntries(entries));
    } catch (e) {
      setPagesErr(String(e.message || e));
    }
  }, []);

  useEffect(() => {
    loadDuel();
    loadDial();
    loadBatch();
    loadPages();
  }, [loadDuel, loadDial, loadBatch, loadPages]);

  async function pickArm(arm) {
    setBatchBusy(true);
    setBatchErr("");
    try {
      await api("/api/dial", { method: "POST", body: JSON.stringify({ arm }) });
      await Promise.all([loadDial(), loadBatch(), loadPages()]);
    } catch (e) {
      setBatchErr(String(e.message || e));
      setBatchBusy(false);
    }
  }

  const currentArm = batch?.active_arm || dialRows.find((r) => r[2] === "当前")?.[0] || null;

  return (
    <div className="kc-stack">
      <Board
        title="跨样本同名关键点 · 多轮对拍报表"
        data={duel}
        err={duelErr}
        busy={duelBusy}
        onRefresh={loadDuel}
        extra={
          <span className="kc-hint">同一撞名批次连跑 3 轮真实动态抽取，双臂分别裁决，成功行集合必须核出相反结果</span>
        }
      />
      <Board
        title="撞名批次 · 按所选作用域重跑"
        data={batch}
        err={batchErr}
        busy={batchBusy}
        onRefresh={loadBatch}
        extra={
          <>
            {dialRows.map(([arm, label]) => (
              <button
                key={arm}
                type="button"
                disabled={batchBusy}
                aria-pressed={currentArm === arm}
                style={
                  currentArm === arm
                    ? { background: "var(--lime)", color: "var(--ink)", borderColor: "var(--lime)" }
                    : undefined
                }
                onClick={() => pickArm(arm)}
              >
                {label}
                {currentArm === arm ? "·当前" : "·切换"}
              </button>
            ))}
          </>
        }
      />
      <div className="kc-grid">
        {CLASH_SAMPLES.map((sid) => (
          <Board
            key={sid}
            title={`各样本关键点页 · ${sid}`}
            data={pages[sid]}
            err={pagesErr && !pages[sid] ? pagesErr : ""}
            busy={!pages[sid]}
          />
        ))}
      </div>
      <p className="kc-foot">
        说明：本页只核跨样本同名关键点的作用域成功行集合与各样本关键点页；双会话当前正文、嵌套层中途截断的成败不并入。
      </p>
    </div>
  );
}

function Shell({ children }) {
  const { sampleId, setSampleId } = useContext(SampleCtx);
  return (
    <div className="lab">
      <aside className="rail">
        <div className="mark">
          雾载
          <small>静态看不到的正文，放到动态迹里抠出来。还原要对，关键点要对，纯静态必须失败。</small>
        </div>
        <nav>
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => (isActive ? "active" : "")}>
              {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="work">
        <div className="topbar">
          <div>
            <h1>动态取证工作台</h1>
            <p>页面只展示摘要、条目和表格，不展示原始结构包。</p>
          </div>
          <div className="sample-pick">
            <label htmlFor="sid">当前样本</label>
            <select id="sid" value={sampleId} onChange={(e) => setSampleId(e.target.value)}>
              <option value="alpha">晨雾样本</option>
              <option value="beta">夜雾样本</option>
              <option value="clash_a">撞名样本·甲</option>
              <option value="clash_b">撞名样本·乙</option>
            </select>
          </div>
        </div>
        {children}
      </main>
    </div>
  );
}

export default function App() {
  const [sampleId, setSampleId] = useState("alpha");
  return (
    <SampleCtx.Provider value={{ sampleId, setSampleId }}>
      <Shell>
        <Routes>
          <Route path="/" element={<SamplesPage />} />
          <Route path="/static" element={<SamplePage endpoint="/api/static" title="静态扫读" />} />
          <Route path="/dynamic" element={<SamplePage endpoint="/api/dynamic" title="动态调试迹" />} />
          <Route path="/payload" element={<SamplePage endpoint="/api/payload" title="荷载还原" />} />
          <Route path="/keypoints" element={<SamplePage endpoint="/api/keypoints" title="关键点对读" />} />
          <Route path="/memslice" element={<SamplePage endpoint="/api/memslice" title="内存切片" />} />
          <Route path="/suite" element={<SuitePage />} />
          <Route path="/keyclash" element={<KeyclashPage />} />
          <Route path="/dial" element={<DialPage />} />
          <Route path="/contrast" element={<SamplePage endpoint="/api/contrast" title="失败对照" />} />
        </Routes>
      </Shell>
    </SampleCtx.Provider>
  );
}
