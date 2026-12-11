import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { ErrorBox, Loading, Nav } from "./components/Bits";
import { EvidenceDrawer, type EvidenceTarget } from "./components/Evidence";
import { go, store, useAsync, useHash } from "./hooks";
import { CompanyShell } from "./pages/Company";
import Guidance from "./pages/Guidance";
import Login from "./pages/Login";
import Portfolio from "./pages/Portfolio";
import Report from "./pages/Report";
import Results from "./pages/Results";

const K_USER = "callwatch-user", K_PF = "callwatch-portfolio-v1";

export default function App() {
  const hash = useHash();
  const [user, setUser] = useState<string | null>(() => store.get<string | null>(K_USER, null));
  const [tickers, setTickers] = useState<string[]>(() => store.get<string[]>(K_PF, []));
  const [evidence, setEvidence] = useState<EvidenceTarget | null>(null);
  const pf = useAsync(tickers.length ? `pf:${tickers.join(",")}` : null, () => api.portfolio(tickers));
  const closeEvidence = useCallback(() => setEvidence(null), []);

  const [, page, arg] = hash.split("/");
  const save = (next: string[]) => { setTickers(next); store.set(K_PF, next); };
  const holdings = pf.data?.holdings ?? [];
  const first = (holdings.find((h) => h.company?.service_status === "service") ?? holdings[0])?.ticker ?? tickers[0] ?? null;
  const needsPortfolio = page === "guidance" || page === "results" || page === "report";
  const redirect = !user && page ? "#/" : (needsPortfolio && !tickers.length) || (page && !["portfolio", "guidance", "results", "report"].includes(page))
    ? "#/portfolio" : (page === "guidance" || page === "results") && !arg && first ? `#/${page}/${first}` : null;
  useEffect(() => { if (redirect) go(redirect); }, [redirect]);
  useEffect(() => { setEvidence(null); }, [hash]);

  if (!page) return <Login user={user} onLogin={(name) => { setUser(name); store.set(K_USER, name); go("#/portfolio"); }} />;
  if (redirect || !user) return null;
  const step = { portfolio: 1, guidance: 2, results: 3, report: 4 }[page] ?? 1;
  const ticker = (arg ?? "").toUpperCase();

  return <>
    <Nav step={step} user={user} first={first} enabled={tickers.length > 0}
      onLogout={() => { setUser(null); store.set(K_USER, null); go("#/"); }} />
    {page === "portfolio" && <Portfolio tickers={tickers} pf={pf} first={first}
      onAdd={(t) => { if (!tickers.includes(t)) save([...tickers, t]); }} onRemove={(t) => save(tickers.filter((x) => x !== t))} />}
    {(page === "guidance" || page === "results") && ticker && <CompanyShell key={ticker} ticker={ticker} base={page} holdings={holdings} onEvidence={setEvidence}>
      {(report) => page === "guidance" ? <Guidance report={report} onEvidence={setEvidence} /> : <Results report={report} onEvidence={setEvidence} />}
    </CompanyShell>}
    {page === "report" && (pf.data ? <Report pf={pf.data} />
      : <main>{pf.error ? <ErrorBox message={pf.error} retry={pf.reload} /> : <div className="pane"><Loading lines={5} /></div>}</main>)}
    {evidence && <EvidenceDrawer target={evidence} onClose={closeEvidence} />}
    <footer>SEC 공시에 기반한 정보이며 투자 권유가 아닙니다.{pf.data?.as_of && ` 판정·리스크 규칙 v1 · 데이터 기준 ${pf.data.as_of} · 주 2회 갱신(월·목)`}</footer>
  </>;
}
