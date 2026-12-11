import type { ReactNode } from "react";
import { api, type CompanyReport, type Holding } from "../api";
import { AskBox } from "../components/AskBox";
import { ErrorBox, InsightCard, Loading, Pill, Rail } from "../components/Bits";
import type { EvidenceTarget } from "../components/Evidence";
import { SERVICE } from "../format";
import { go, useAsync } from "../hooks";

/** S-03·S-04 공통 틀: 왼쪽 보유 종목, 오른쪽 종목 리포트. 판정 데이터가 없는 종목은 상태에 맞는 안내를 보여 준다. */
export function CompanyShell({ ticker, base, holdings, onEvidence, children }: {
  ticker: string; base: "guidance" | "results"; holdings: Holding[];
  onEvidence: (t: EvidenceTarget) => void; children: (report: CompanyReport) => ReactNode;
}) {
  const rep = useAsync(`co:${ticker}`, () => api.company(ticker));
  const c = rep.data?.company;
  const covered = c && c.service_status === "service" && c.is_featured;
  return <main><div className="cols" style={{ gridTemplateColumns: "190px 1fr" }}>
    <Rail holdings={holdings} current={ticker} base={base} />
    <div style={{ minWidth: 0, display: "flex", flexDirection: "column", gap: 16 }}>
      {rep.loading && !rep.data && <div className="pane"><Loading lines={5} /></div>}
      {rep.error && <div className="pane"><h2>{ticker}</h2><ErrorBox message={rep.error} retry={rep.reload} />
        <div><button className="btn ghost" onClick={() => go("#/portfolio")}>← 포트폴리오로</button></div></div>}
      {rep.data && c && covered && children(rep.data)}
      {rep.data && c && !covered && <div className="pane">
        <div className="row"><h2>{c.ticker} · {c.name}</h2><Pill v={SERVICE[c.service_status]} /></div>
        {c.service_status === "service" ? <>
          <InsightCard i={{ tone: "hold", title: "이 종목은 구조화된 가이던스와 판정이 아직 없습니다.",
            body: "판정·리스크는 주요 종목만 제공합니다. 공시 질의응답으로 가이던스를 확인할 수 있습니다." }} />
          <AskBox ticker={c.ticker} chips={["다음 분기 매출 가이던스는 얼마인가요?", "경영진은 무엇을 강조했나요?"]} onEvidence={onEvidence} />
        </> : <>
          <InsightCard i={{ tone: "hold", title: SERVICE[c.service_status][0], body: c.service_reason ?? "제공되는 데이터가 없습니다." }} />
          <div><button className="btn ghost" onClick={() => go("#/portfolio")}>← 포트폴리오로</button></div>
        </>}
      </div>}
    </div>
  </div></main>;
}
