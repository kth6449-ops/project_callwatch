import { useCallback, useEffect, useState } from "react";
import { api, userName, USERS, type Portfolio as PortfolioData } from "./api";
import { ErrorBox, Loading, Nav } from "./components/Bits";
import { EvidenceDrawer, type EvidenceTarget } from "./components/Evidence";
import { go, store, useHash, type Async } from "./hooks";
import { CompanyShell } from "./pages/Company";
import Guidance from "./pages/Guidance";
import Login from "./pages/Login";
import Portfolio from "./pages/Portfolio";
import Report from "./pages/Report";
import Results from "./pages/Results";

const K_USER = "callwatch-user-id";

// 화면마다 다른 월스트리트 사진 (Wikimedia Commons). 사진이 뜨지 않으면 그라데이션만 보인다.
const commons = (file: string) => `https://commons.wikimedia.org/wiki/Special:FilePath/${encodeURIComponent(file)}?width=1920`;
const PAGE_BG: Record<string, string> = {
  portfolio: commons("Photos NewYork1 032.jpg"),                                      // 월스트리트 거리
  guidance: commons("NYC NYSE.jpg"),                                                  // 뉴욕증권거래소 정면
  results: commons("Federal Hall NYC1.jpg"),                                          // 월스트리트의 페더럴 홀
  report: commons("Bank of New York Building (One Wall Street) (7237042502).jpg"),    // 원 월스트리트
};

/** 고른 사용자의 포트폴리오를 서버에서 읽고 저장한다. 사용자가 바뀌면 그 사용자의 것으로 바뀐다. */
function useUserPortfolio(userId: string | null): Async<PortfolioData> & { saving: boolean; save: (tickers: string[]) => void } {
  const [state, setState] = useState<{ data: PortfolioData | null; error: string | null; loading: boolean }>(
    { data: null, error: null, loading: userId != null });
  const [saving, setSaving] = useState(false);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!userId) { setState({ data: null, error: null, loading: false }); return; }
    let alive = true;
    setState({ data: null, error: null, loading: true });
    api.userPortfolio(userId).then((data) => { if (alive) setState({ data, error: null, loading: false }); })
      .catch((e: Error) => { if (alive) setState({ data: null, error: e.message, loading: false }); });
    return () => { alive = false; };
  }, [userId, tick]);
  const save = useCallback((tickers: string[]) => {
    if (!userId) return;
    setSaving(true);
    api.saveUserPortfolio(userId, tickers)
      .then((data) => setState({ data, error: null, loading: false }))
      .catch((e: Error) => setState((s) => ({ ...s, error: `저장하지 못했습니다. ${e.message}` })))
      .finally(() => setSaving(false));
  }, [userId]);
  return { ...state, reload: () => setTick((t) => t + 1), saving, save };
}

export default function App() {
  const hash = useHash();
  const [user, setUser] = useState<string | null>(() => {
    const saved = store.get<string | null>(K_USER, null);
    return USERS.some((u) => u.id === saved) ? saved : null;
  });
  const [evidence, setEvidence] = useState<EvidenceTarget | null>(null);
  const pf = useUserPortfolio(user);
  const closeEvidence = useCallback(() => setEvidence(null), []);

  const [, page, arg] = hash.split("/");
  const holdings = pf.data?.holdings ?? [];
  const tickers = holdings.map((h) => h.ticker);
  const first = (holdings.find((h) => h.company?.service_status === "service") ?? holdings[0])?.ticker ?? null;
  const known = ["portfolio", "guidance", "results", "report"];
  const needsPortfolio = page === "guidance" || page === "results" || page === "report";
  const ready = pf.data != null;                     // 불러오는 동안에는 "비어 있음"으로 보고 돌려보내지 않는다
  const redirect = !user && page ? "#/"
    : page && !known.includes(page) ? "#/portfolio"
      : needsPortfolio && ready && !tickers.length ? "#/portfolio"
        : (page === "guidance" || page === "results") && !arg && first ? `#/${page}/${first}` : null;
  useEffect(() => { if (redirect) go(redirect); }, [redirect]);
  useEffect(() => { setEvidence(null); }, [hash]);

  if (!page) return <Login user={user} onLogin={(id) => { setUser(id); store.set(K_USER, id); go("#/portfolio"); }} />;
  if (redirect || !user) return null;
  const step = { portfolio: 1, guidance: 2, results: 3, report: 4 }[page] ?? 1;
  const ticker = (arg ?? "").toUpperCase();
  const waiting = needsPortfolio && !ready;

  return <>
    <div className="pagebg" key={page} style={{ ["--page-bg" as string]: `url("${PAGE_BG[page] ?? ""}")` }} aria-hidden="true" />
    <Nav step={step} user={userName(user)} first={first} enabled={tickers.length > 0}
      onLogout={() => { setUser(null); store.set(K_USER, null); go("#/"); }} />
    {page === "portfolio" && <Portfolio user={userName(user)} tickers={tickers} pf={pf} saving={pf.saving} first={first}
      onAdd={(t) => { if (!tickers.includes(t)) pf.save([...tickers, t]); }} onRemove={(t) => pf.save(tickers.filter((x) => x !== t))} />}
    {waiting && <main>{pf.error ? <ErrorBox message={pf.error} retry={pf.reload} /> : <div className="pane"><Loading lines={5} /></div>}</main>}
    {!waiting && (page === "guidance" || page === "results") && ticker &&
      <CompanyShell key={ticker} ticker={ticker} base={page} holdings={holdings} onEvidence={setEvidence}>
        {(report) => page === "guidance" ? <Guidance report={report} onEvidence={setEvidence} /> : <Results report={report} onEvidence={setEvidence} />}
      </CompanyShell>}
    {!waiting && page === "report" && pf.data && <Report pf={pf.data} />}
    {evidence && <EvidenceDrawer target={evidence} onClose={closeEvidence} />}
    <footer>SEC 공시에 기반한 정보이며 투자 권유가 아닙니다.{pf.data?.as_of && ` 판정·리스크 규칙 v1 · 데이터 기준 ${pf.data.as_of} · 주 2회 갱신(월·목)`}</footer>
  </>;
}
