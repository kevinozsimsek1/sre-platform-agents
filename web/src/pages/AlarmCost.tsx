import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Search as SearchIcon, TriangleAlert } from "lucide-react";
import { api } from "../lib/api";
import type { AlarmCost as AlarmData, AlarmRow } from "../lib/types";
import { Empty, ErrorBox, Freshness, Info, Loading, PageHeader, Panel, Pill, Section, Stat, td, tdn, th, thr, type Tone } from "../components/ui";

const usd = (n: number | null | undefined) =>
  n == null ? "—" : `$${n.toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const usd4 = (n: number) => `$${n.toLocaleString("tr-TR", { minimumFractionDigits: 4, maximumFractionDigits: 4 })}`;
const ay = (s: string) =>
  s ? new Date(s + "T00:00:00").toLocaleDateString("tr-TR", { month: "long", year: "numeric" }) : "—";

/** Bulgu etiketleri. Ton "ne kadar acil" değil, "ne kadar kesin" anlatır:
 *  kırmızı = ölçülmüş bozukluk, sarı = şüphe, gri = bilgi. */
const FLAG: Record<string, { label: string; tone: Tone }> = {
  "eylem yok": { label: "eylemi yok", tone: "crit" },
  "veri gelmiyor": { label: "veri gelmiyor", tone: "crit" },
  "eylem kapali": { label: "eylemleri kapalı", tone: "warn" },
  "surekli alarmda": { label: "sürekli alarmda", tone: "warn" },
  "hic calmadi": { label: "30 gündür çalmadı", tone: "mute" },
};

const STATE: Record<string, { label: string; tone: Tone }> = {
  OK: { label: "normal", tone: "good" },
  ALARM: { label: "alarmda", tone: "crit" },
  INSUFFICIENT_DATA: { label: "veri yok", tone: "warn" },
};

function Flag({ code }: { code: string }) {
  const f = FLAG[code];
  if (!f) return <Pill tone="mute">{code}</Pill>;
  return <Pill tone={f.tone}>{f.label}</Pill>;
}

function Row({ a }: { a: AlarmRow }) {
  const [open, setOpen] = useState(false);
  const st = STATE[a.state] ?? { label: a.state, tone: "mute" as Tone };
  return (
    <>
      <tr>
        <td className={td}>
          <button type="button" onClick={() => setOpen((v) => !v)} className="inline-flex items-start gap-1.5 text-left hover:text-accent">
            {open ? <ChevronDown size={13} className="mt-1 shrink-0" /> : <ChevronRight size={13} className="mt-1 shrink-0" />}
            <span className="min-w-0">
              <span className="font-medium break-all">{a.name}</span>
              <span className="block text-[12px] text-ink-3">{a.class_label} · {a.region}</span>
            </span>
          </button>
        </td>
        <td className={td}><Pill tone={st.tone}>{st.label}</Pill></td>
        <td className={tdn}>{a.alarm_transitions}</td>
        <td className={td}>
          <span className="flex flex-wrap gap-1">
            {a.flags.length === 0 ? <span className="text-ink-3">—</span> : a.flags.map((f) => <Flag key={f} code={f} />)}
          </span>
        </td>
        <td className={tdn}>{a.usd_month ? usd4(a.usd_month) : "—"}</td>
      </tr>
      {open && (
        <tr>
          <td className={`${td} bg-canvas`} colSpan={5}>
            <dl className="grid gap-x-6 gap-y-1.5 sm:grid-cols-[auto_1fr]">
              <dt className="text-[12.5px] font-semibold text-ink-3">Neye bakıyor</dt>
              <dd className="font-mono text-[12.5px] break-all">{a.what}</dd>
              {a.threshold && (<>
                <dt className="text-[12.5px] font-semibold text-ink-3">Eşik</dt>
                <dd className="font-mono text-[12.5px]">{a.threshold}</dd>
              </>)}
              {a.period_s != null && (<>
                <dt className="text-[12.5px] font-semibold text-ink-3">Period</dt>
                <dd className="font-mono text-[12.5px]">{a.period_s} sn</dd>
              </>)}
              <dt className="text-[12.5px] font-semibold text-ink-3">Eylem</dt>
              <dd className="text-[13px]">
                {a.actions === 0
                  ? <span className="text-crit">Tanımlı eylem yok — çalsa bile kimseye gitmiyor.</span>
                  : `${a.actions} eylem tanımlı`}
              </dd>
              <dt className="text-[12.5px] font-semibold text-ink-3">Ölçüm</dt>
              <dd className="text-[13px] text-ink-2">{a.evidence}</dd>
              <dt className="text-[12.5px] font-semibold text-ink-3">Tutarın dayanağı</dt>
              <dd className="text-[13px] text-ink-2">{a.basis}</dd>
              <dt className="text-[12.5px] font-semibold text-ink-3">Sınıf</dt>
              <dd className="text-[13px] text-ink-2">{a.note}</dd>
            </dl>
          </td>
        </tr>
      )}
    </>
  );
}

export default function AlarmCost() {
  const qc = useQueryClient();
  const [period, setPeriod] = useState<string>("");
  const [search, setSearch] = useState("");
  const [onlyFlagged, setOnlyFlagged] = useState(false);

  const path = period ? `/alarm-cost?period=${encodeURIComponent(period)}` : "/alarm-cost";
  const q = useQuery<AlarmData>({ queryKey: ["alarm-cost", period], queryFn: () => api(path), staleTime: 600_000 });

  if (q.isLoading) return <Loading label="Alarmlar ve son 30 günlük geçmişleri okunuyor" />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data!;

  const picker = (d.periods ?? []).length > 0 && (
    <select
      value={period || (d.available ? d.period ?? "" : "")}
      onChange={(e) => setPeriod(e.target.value)}
      aria-label="Fatura dönemi"
      className="rounded-md border border-edge bg-panel px-2 py-1 text-[13px] text-ink"
    >
      {(d.periods ?? []).map((p) => (
        <option key={p.start} value={p.start}>{ay(p.start)}{p.partial ? " (sürüyor)" : ""}</option>
      ))}
    </select>
  );

  if (!d.available) {
    return (
      <>
        <PageHeader eyebrow="Maliyet" title="Alarm maliyeti" actions={picker || undefined} />
        <Panel className="flex items-start gap-3 border-warn/40 p-4">
          <TriangleAlert size={18} className="mt-0.5 shrink-0 text-warn" />
          <div className="flex flex-col gap-1 text-[14px]">
            <b className="font-semibold">Okunamadı.</b>
            <p className="text-ink-2">{d.reason}</p>
            <p className="text-ink-2">
              Portala <span className="font-mono text-[12.5px]">cloudwatch:DescribeAlarms</span> ve{" "}
              <span className="font-mono text-[12.5px]">cloudwatch:DescribeAlarmHistory</span> okuma yetkisi,
              birim fiyat için de <span className="font-mono text-[12.5px]">ce:GetCostAndUsage</span> gerekiyor.
            </p>
          </div>
        </Panel>
      </>
    );
  }

  const s = d.summary;
  const list = d.alarms
    .filter((a) => !onlyFlagged || a.flags.length > 0)
    .filter((a) => {
      const t = search.trim().toLocaleLowerCase("tr");
      return !t || a.name.toLocaleLowerCase("tr").includes(t) || a.what.toLocaleLowerCase("tr").includes(t);
    });

  return (
    <>
      <PageHeader eyebrow="Maliyet" title="Alarm maliyeti"
        actions={<div className="flex flex-wrap items-center gap-2">
          {picker}
          <Freshness at={d.fetched_at} busy={q.isFetching}
            onRefresh={() => qc.fetchQuery({ queryKey: ["alarm-cost", period], queryFn: () => api(`${path}${path.includes("?") ? "&" : "?"}refresh=true`) })} />
        </div>}>
        <p className="max-w-[82ch] text-[15px] text-ink-2">
          Alarm ücreti <b className="font-semibold">sabit bir var olma ücretidir</b>: alarm hiç çalmasa,
          kimse bakmasa, eylemi bile tanımlı olmasa da her ay aynı para ödenir. Bu yüzden buradaki soru
          "alarm pahalı mı" değil, <b className="font-semibold">"bu alarmın karşılığı var mı"</b>.
          Alarm listesi her zaman bugünün gerçeğidir; yanındaki fatura seçtiğin döneme aittir.
        </p>
      </PageHeader>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat value={s.alarms} label="alarm"
          hint={`${d.regions.join(", ")} · ${s.sub_minute} tanesi 60 sn altı period`} />
        <Stat value={usd(s.usd_month)} label="alarm başına doğrulanmış tutar"
          hint={<span className="inline-flex items-center gap-1">{ay(d.period || "")} faturası
            <Info title="Neden faturanın tamamı değil" align="right">
              Fatura kalemindeki miktarın gerçekten "alarm başına bir birim" olduğu
              doğrulanabilen sınıflar toplanır. Doğrulanamayan kalemler alarmlara bölünmez;
              aşağıda ayrı listelenir. Uydurmaktansa açıkta bırakmak tercih edildi.
            </Info></span>} />
        <Stat value={s.no_actions + s.insufficient} label="ölçülmüş bozukluk"
          tone={s.no_actions + s.insufficient > 0 ? "crit" : undefined}
          hint={`${s.no_actions} eylemsiz · ${s.insufficient} veri gelmiyor`} />
        <Stat value={s.never_fired} label="30 gündür çalmadı"
          hint="tek başına 'gereksiz' demek değil" />
      </div>

      {d.unattributed.length > 0 && (
        <Panel className="flex flex-col gap-2 border-warn/40 p-4 text-[14px]">
          <b className="font-semibold">Alarmlara dağıtılmayan fatura kalemleri</b>
          <p className="text-ink-2">
            Bu kalemlerin miktarı alarm sayısıyla örtüşmüyor, yani alarm başına bir birim saymıyorlar.
            Neyi saydıkları doğrulanmadan tutarları tek tek alarmlara bölünmedi.
          </p>
          <ul className="flex flex-col gap-1.5">
            {d.unattributed.map((u) => (
              <li key={u.usage_type} className="flex flex-wrap items-baseline gap-2 text-[13.5px]">
                <span className="font-mono text-[12.5px]">{u.usage_type}</span>
                <b className="font-semibold">{usd(u.bill_usd)}</b>
                <span className="text-ink-3">
                  faturada {u.bill_alarm_months} birim, hesapta {u.count} alarm
                  {u.qty_ratio != null && ` (alarm başına ${u.qty_ratio} birim)`}
                </span>
              </li>
            ))}
          </ul>
        </Panel>
      )}

      <Section title="Fatura sınıfları" aside={`${ay(d.period || "")}${d.period_partial ? " · ay sürüyor" : ""}`}>
        <Panel className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-[13.5px]">
            <thead>
              <tr>
                <th className={th}>Sınıf</th>
                <th className={thr}>Bugünkü alarm</th>
                <th className={thr}>Beklenen birim</th>
                <th className={thr}>Faturadaki birim</th>
                <th className={thr}>Birim fiyat</th>
                <th className={thr}>Fatura</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-edge-soft">
              {Object.entries(d.classes).map(([k, c]) => (
                <tr key={k}>
                  <td className={td}>
                    <span className="font-medium">{c.label}</span>
                    <span className="block font-mono text-[11.5px] text-ink-3">{c.usage_type}</span>
                    <span className="block text-[12.5px] text-ink-2">{c.note}</span>
                  </td>
                  <td className={tdn}>{c.count}</td>
                  <td className={tdn}>{c.expected_alarm_months}</td>
                  <td className={tdn}>
                    {c.bill_alarm_months}
                    {!c.per_alarm && c.bill_usd > 0 && <span className="block text-[11.5px] text-warn">örtüşmüyor</span>}
                  </td>
                  <td className={tdn}>{c.unit_usd ? usd4(c.unit_usd) : "—"}</td>
                  <td className={tdn}>{usd(c.bill_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
        <p className="text-[13px] text-ink-3">
          "Beklenen birim" = bugünkü alarm sayısı × dönemin geçen kısmı ({Math.round(d.elapsed * 100)}%).
          Faturadaki birimle örtüşüyorsa o sınıfın tutarı alarmlara dağıtılır.
        </p>
      </Section>

      <Section title="Alarmlar" aside={`ölçümün bedeli: ${d.api_calls} API çağrısı · ${usd4(d.api_usd)}`}>
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-0 flex-1 sm:max-w-[320px]">
            <SearchIcon size={14} className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-ink-3" />
            <input type="search" value={search} onChange={(e) => setSearch(e.target.value)}
              placeholder="Alarm adı ya da metrik ara" aria-label="Alarm ara"
              className="w-full rounded-md border border-edge bg-panel py-1.5 pr-2.5 pl-8 text-[13.5px] text-ink outline-none focus:border-accent" />
          </div>
          <label className="inline-flex cursor-pointer items-center gap-2 text-[13.5px] text-ink-2">
            <input type="checkbox" checked={onlyFlagged} onChange={(e) => setOnlyFlagged(e.target.checked)}
              className="size-4 rounded border-edge" />
            yalnızca bulgusu olanlar
          </label>
          <span className="text-[12.5px] text-ink-3">{list.length} / {d.alarms.length} alarm</span>
        </div>
        {list.length === 0 ? <Empty>Eşleşen alarm yok.</Empty> : (
          <Panel className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-[13.5px]">
              <thead>
                <tr>
                  <th className={th}>Alarm</th>
                  <th className={th}>Durum</th>
                  <th className={thr}>30 günde çalma</th>
                  <th className={th}>Bulgu</th>
                  <th className={thr}>Aylık</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-edge-soft">
                {list.map((a) => <Row key={`${a.region}-${a.name}`} a={a} />)}
              </tbody>
            </table>
          </Panel>
        )}
      </Section>

      <Section title="Nasıl okunur">
        <Panel className="flex flex-col gap-2 p-4 text-[14px]">
          <ol className="flex list-decimal flex-col gap-2 pl-5 text-ink-2">
            <li>
              <b className="font-medium text-ink">Kırmızı bulgular ölçülmüş bozukluklar.</b> "Eylemi yok",
              alarmın çaldığında kimseye haber vermediği anlamına gelir — izlemenin hiçbir işe yaramadığı
              durumdur. "Veri gelmiyor" ise alarmın izlediği metriğin artık üretilmediğini söyler;
              alarm ayakta ama fiilen ölü.
            </li>
            <li>
              <b className="font-medium text-ink">"30 gündür çalmadı" bir suçlama değil.</b> Bir alarmın hiç
              çalmaması, izlediği şeyin hiç bozulmadığı anlamına da gelebilir. Bu yüzden gri etiketli:
              silmeden önce neyi koruduğuna bakmak gerekir.
            </li>
            <li>
              <b className="font-medium text-ink">Period ücreti değiştirmez.</b> Ücret alarm başınadır;
              period'u büyütmek alarm ücretini düşürmez, yalnızca metrik sorgusu tarafını hafifletir.
              Alarm ücretini düşüren tek şey alarmı silmektir.
            </li>
            <li>
              <b className="font-medium text-ink">Dönemi değiştirmek alarm listesini değiştirmez.</b>
              Liste her zaman bugünkü alarmları gösterir; seçtiğin dönem yalnızca kıyaslanan faturadır.
              Aradaki fark, o dönemden bu yana eklenen ya da silinen alarmları ele verir.
            </li>
          </ol>
        </Panel>
      </Section>
    </>
  );
}
