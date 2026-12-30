import { useState } from "react";
import { AlertTriangle, Check, ChevronDown, Link2, X } from "lucide-react";
import type { AgentReport, Evidence, Hypothesis } from "../lib/types";
import { fmtDateTime } from "../lib/format";
import { Info, Pill, type Tone } from "./ui";

const KLASS: Record<Evidence["klass"], { label: string; tone: Tone; hint: string }> = {
  observed: { label: "ölçüldü", tone: "good", hint: "Portalın kendi ölçtüğü olgu; kaynağı gösterilebilir." },
  declared: { label: "beyan", tone: "mute", hint: "İnsanın yazdığı açıklama. Doğru olmak zorunda değil." },
  inferred: { label: "çıkarım", tone: "accent", hint: "Portalın eşik kuralıyla veriden çıkardığı sonuç." },
  stale: { label: "bayat", tone: "warn", hint: "Elimizde var ama tazeliği şüpheli." },
  unknown: { label: "yok", tone: "warn", hint: "Bakılması gereken ama veremediğimiz veri." },
};

const VERDICT: Record<Hypothesis["verdict"], { label: string; tone: Tone }> = {
  supported: { label: "kanıt destekliyor", tone: "crit" },
  refuted: { label: "elendi", tone: "good" },
  untested: { label: "test edilmedi", tone: "mute" },
};

/** Kanıt atıfları: [ev-03] rozetleri, üzerine gelince kanıtın kendisi. */
function Cites({ ids, evidence }: { ids: string[]; evidence: Evidence[] }) {
  if (!ids.length) return null;
  return (
    <span className="inline-flex flex-wrap gap-1 align-middle">
      {ids.map((id) => {
        const e = evidence.find((x) => x.id === id);
        return (
          <a
            key={id}
            href={`#${id}`}
            title={e ? `${e.claim}\n\nkaynak: ${e.source}` : "bu kanıt bulunamadı"}
            className="rounded bg-accent-soft px-1.5 font-mono text-[11px] font-semibold text-accent"
          >
            {id}
          </a>
        );
      })}
    </span>
  );
}

function Field({ label, value, hint }: { label: string; value: string; hint?: string }) {
  if (!value) return null;
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="flex items-center gap-1 text-[11.5px] font-semibold tracking-wide text-ink-3 uppercase">
        {label}
        {hint && <Info title={label}>{hint}</Info>}
      </dt>
      <dd className="text-[13.5px] leading-relaxed">{value}</dd>
    </div>
  );
}

type Props = {
  report: AgentReport;
  evidence: Evidence[];
  /** Hüküm verme kapalıysa (ör. rapor denetlenememişse) gizlenir. */
  onVerdict?: (correct: boolean, cause: string) => void;
  verdictBusy?: boolean;
  verdictError?: string | null;
  confirmed?: { cause: string; by: string | null; at: number } | null;
};

/** Agent raporu: her iddianın arkasında kanıt atfı, sonunda insanın hükmü. */
export default function AgentReportView({ report, evidence, onVerdict, verdictBusy, verdictError, confirmed }: Props) {
  const [openEv, setOpenEv] = useState(false);
  const [wrong, setWrong] = useState(false);
  const [cause, setCause] = useState("");
  const problems = report.problems ?? [];

  return (
    <div className="flex flex-col gap-4">
      {problems.length > 0 && (
        <div className="flex flex-col gap-1.5 rounded-md border border-warn/40 bg-warn-soft px-3.5 py-2.5">
          <p className="flex items-center gap-1.5 text-[13px] font-semibold text-warn">
            <AlertTriangle size={14} /> Portal bu raporda {problems.length} sorun buldu
          </p>
          <ul className="flex list-disc flex-col gap-0.5 pl-5 text-[13px] text-ink-2">
            {problems.map((p, i) => <li key={i}>{p}</li>)}
          </ul>
          <p className="text-[12px] text-ink-3">
            Dayanaksız iddia silinmez, işaretlenir: neyin uydurulduğunu görebilmen için.
          </p>
        </div>
      )}

      {report.symptom && (
        <div className="flex flex-col gap-1">
          <h4 className="text-[11.5px] font-semibold tracking-wide text-ink-3 uppercase">Belirti</h4>
          <p className="text-[14px] leading-relaxed">
            {report.symptom} <Cites ids={report.symptom_cites} evidence={evidence} />
          </p>
        </div>
      )}

      {report.hypotheses.length > 0 && (
        <div className="flex flex-col gap-2">
          <h4 className="flex items-center gap-1 text-[11.5px] font-semibold tracking-wide text-ink-3 uppercase">
            Hipotezler
            <Info title="Hipotezler">
              Elenenler de burada kalır. "Bu değildi" bilgisi, ekibin aynı yoldan ikinci kez
              gitmesini engellediği için en az "buydu" kadar değerli.
            </Info>
          </h4>
          <ul className="flex flex-col gap-2">
            {report.hypotheses.map((h, i) => (
              <li key={i} className="flex flex-col gap-1 rounded-md bg-canvas px-3.5 py-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <Pill tone={VERDICT[h.verdict].tone}>{VERDICT[h.verdict].label}</Pill>
                  <span className="text-[13.5px] font-semibold">{h.name}</span>
                  <Cites ids={h.cites} evidence={evidence} />
                </div>
                {h.why && <p className="text-[13px] text-ink-2">{h.why}</p>}
                {h.verdict === "untested" && h.next_check && (
                  <p className="text-[12.5px] text-ink-3">
                    <span className="font-semibold">Ayırt edecek ölçüm:</span> {h.next_check}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {report.reading && (
        <div className="flex flex-col gap-1">
          <h4 className="text-[11.5px] font-semibold tracking-wide text-ink-3 uppercase">Okuma</h4>
          <p className="text-[14px] leading-relaxed">{report.reading}</p>
        </div>
      )}

      <dl className="grid gap-3 sm:grid-cols-2">
        <Field label="Kesinleşen" value={report.established} />
        <Field label="Varsayılan" value={report.assumed} hint="Doğrulanmamış kabul. Yanlışsa okuma çöker." />
        <Field label="Eksik" value={report.missing} />
        <Field label="Sıradaki en bilgilendirici ölçüm" value={report.most_informative} />
      </dl>

      {evidence.length > 0 && (
        <div className="flex flex-col gap-2 border-t border-edge-soft pt-3">
          <button
            type="button"
            onClick={() => setOpenEv((v) => !v)}
            aria-expanded={openEv}
            className="flex w-fit items-center gap-1.5 text-[13px] font-semibold text-ink-2 hover:text-ink"
          >
            <ChevronDown size={14} className={openEv ? "rotate-180 transition" : "transition"} />
            <Link2 size={13} /> Kanıt zinciri ({evidence.length})
          </button>
          {openEv && (
            <ul className="flex flex-col gap-1.5">
              {evidence.map((e) => (
                <li key={e.id} id={e.id} className="flex flex-col gap-0.5 rounded-md bg-canvas px-3 py-2 target:ring-2 target:ring-accent">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded bg-accent-soft px-1.5 font-mono text-[11px] font-semibold text-accent">{e.id}</span>
                    <Pill tone={KLASS[e.klass].tone} title={KLASS[e.klass].hint}>{KLASS[e.klass].label}</Pill>
                    <span className="font-mono text-[11.5px] text-ink-3">{fmtDateTime(e.collected_at)}</span>
                  </div>
                  <p className="text-[13px]">{e.claim}</p>
                  <p className="font-mono text-[11.5px] break-all text-ink-3">← {e.source}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {confirmed ? (
        <div className="flex flex-col gap-0.5 rounded-md border border-good/40 bg-good-soft px-3.5 py-2.5">
          <p className="flex items-center gap-1.5 text-[13px] font-semibold text-good">
            <Check size={14} /> Sebep onaylandı
          </p>
          <p className="text-[13.5px]">{confirmed.cause}</p>
          <p className="text-[12px] text-ink-3">
            {confirmed.by ?? "bilinmiyor"} · {fmtDateTime(confirmed.at)} · hafızaya yazıldı
          </p>
        </div>
      ) : onVerdict ? (
        <div className="flex flex-col gap-2 border-t border-edge-soft pt-3">
          <p className="text-[12.5px] text-ink-3">
            Hafızaya yalnızca senin onayladığın sebep yazılır. Onaylamazsan hiçbir şey kaydedilmez.
          </p>
          {!wrong ? (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={verdictBusy || !report.reading}
                onClick={() => onVerdict(true, "")}
                title={report.reading ? "Okumayı onayla ve hafızaya yaz" : "Agent bir okuma üretmemiş"}
                className="inline-flex items-center gap-1.5 rounded-md bg-good px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-60"
                data-audit="Agent raporu: doğru"
              >
                <Check size={14} /> Doğru
              </button>
              <button
                type="button"
                disabled={verdictBusy}
                onClick={() => setWrong(true)}
                className="inline-flex items-center gap-1.5 rounded-md border border-edge px-3 py-1.5 text-[13px] text-ink-2 hover:text-ink disabled:opacity-60"
                data-audit="Agent raporu: yanlış"
              >
                <X size={14} /> Hayır, asıl sebep…
              </button>
            </div>
          ) : (
            <div className="flex flex-col gap-2">
              <label className="text-[12.5px] text-ink-2" htmlFor="real-cause">Asıl sebep neydi?</label>
              <textarea
                id="real-cause"
                value={cause}
                onChange={(e) => setCause(e.target.value)}
                rows={2}
                maxLength={1000}
                placeholder="ör. orders-db bağlantı havuzu 10:58'de doldu, throttle sonuçtu"
                className="w-full resize-y rounded-md border border-edge bg-canvas px-3 py-2 text-sm placeholder:text-ink-3"
              />
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={verdictBusy || !cause.trim()}
                  onClick={() => onVerdict(false, cause.trim())}
                  className="rounded-md bg-accent px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-60"
                  data-audit="Agent raporu: asıl sebep yazıldı"
                >
                  Kaydet
                </button>
                <button type="button" onClick={() => { setWrong(false); setCause(""); }} className="text-[13px] text-ink-3 hover:text-ink">
                  Vazgeç
                </button>
              </div>
            </div>
          )}
          {verdictError && <p className="text-[13px] text-crit">{verdictError}</p>}
        </div>
      ) : null}
    </div>
  );
}
