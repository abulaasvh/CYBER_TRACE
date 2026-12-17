"use client";

/**
 * Client-side in-memory Demo Store for NEXT_PUBLIC_DEMO_MODE=true.
 * Reads static snapshots from /demo-data/ and never contacts any backend server.
 * State resets on full page refresh.
 */

export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH || "";

export function demoAssetUrl(relPath: string): string {
  const clean = relPath.startsWith("/") ? relPath : `/${relPath}`;
  return `${BASE_PATH}${clean}`;
}

async function fetchDemoJson<T>(file: string): Promise<T> {
  const res = await fetch(demoAssetUrl(`/demo-data/${file}`));
  if (!res.ok) {
    throw new Error(`Failed to load demo snapshot: ${file}`);
  }
  return (await res.json()) as T;
}

export async function sha256HexBrowser(buf: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", buf);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

type AnyRec = Record<string, any>;

interface DemoSnapshotCache {
  complaints: AnyRec[];
  indicators: AnyRec[];
  campaigns: AnyRec[];
  graph: AnyRec;
  lookalikes: AnyRec;
  related: Record<string, AnyRec>;
  scans: AnyRec[];
  domainIntel: Record<string, AnyRec>;
  blacklist: Record<string, AnyRec>;
  domainHistory: Record<string, AnyRec>;
  domainStatus: Record<string, AnyRec>;
  payments: Record<string, AnyRec>;
  infraClusters: AnyRec;
  assessments: AnyRec[];
  records: AnyRec[];
  riskRules: AnyRec;
  evidence: AnyRec[];
  vaultCheck: AnyRec;
  timelines: Record<string, AnyRec>;
  sampleNotice: AnyRec | null;
  snapshotMeta: AnyRec;
}

class DemoStore {
  private cachePromise: Promise<DemoSnapshotCache> | null = null;
  private verifications = new Map<number, AnyRec>();
  private verificationHistory = new Map<number, AnyRec[]>();
  private notices: AnyRec[] = [];
  private tamperedScanIds = new Set<number>();
  private extraUploadedCount = 0;

  async load(): Promise<DemoSnapshotCache> {
    if (!this.cachePromise) {
      this.cachePromise = (async () => {
        const [
          complaints,
          indicators,
          campaignsWrap,
          graph,
          lookalikes,
          related,
          scansWrap,
          domainIntel,
          blacklist,
          domainHistory,
          domainStatus,
          payments,
          infraClusters,
          assessmentsWrap,
          recordsWrap,
          riskRules,
          evidence,
          vaultCheck,
          timelines,
          sampleNotice,
          snapshotMeta,
        ] = await Promise.all([
          fetchDemoJson<AnyRec[]>("complaints.json"),
          fetchDemoJson<AnyRec[]>("indicators.json"),
          fetchDemoJson<AnyRec>("campaigns.json"),
          fetchDemoJson<AnyRec>("graph.json"),
          fetchDemoJson<AnyRec>("lookalikes.json"),
          fetchDemoJson<Record<string, AnyRec>>("related_complaints.json"),
          fetchDemoJson<AnyRec>("scans.json"),
          fetchDemoJson<Record<string, AnyRec>>("domain_intel.json"),
          fetchDemoJson<Record<string, AnyRec>>("blacklist.json"),
          fetchDemoJson<Record<string, AnyRec>>("domain_history.json"),
          fetchDemoJson<Record<string, AnyRec>>("domain_status.json"),
          fetchDemoJson<Record<string, AnyRec>>("payments.json"),
          fetchDemoJson<AnyRec>("infrastructure_clusters.json"),
          fetchDemoJson<AnyRec>("assessments.json"),
          fetchDemoJson<AnyRec>("consolidated_records.json"),
          fetchDemoJson<AnyRec>("risk_rules.json"),
          fetchDemoJson<AnyRec[]>("evidence.json"),
          fetchDemoJson<AnyRec>("vault_check.json"),
          fetchDemoJson<Record<string, AnyRec>>("timelines.json"),
          fetchDemoJson<AnyRec | null>("sample_notice.json"),
          fetchDemoJson<AnyRec>("snapshot_meta.json"),
        ]);

        return {
          complaints,
          indicators,
          campaigns: campaignsWrap.campaigns ?? [],
          graph,
          lookalikes,
          related,
          scans: scansWrap.scans ?? [],
          domainIntel,
          blacklist,
          domainHistory,
          domainStatus,
          payments,
          infraClusters,
          assessments: assessmentsWrap.assessments ?? [],
          records: recordsWrap.records ?? [],
          riskRules,
          evidence,
          vaultCheck,
          timelines,
          sampleNotice,
          snapshotMeta,
        };
      })();
    }
    return this.cachePromise;
  }

  toggleTamperScan(scanId: number): boolean {
    if (this.tamperedScanIds.has(scanId)) {
      this.tamperedScanIds.delete(scanId);
      return false;
    }
    this.tamperedScanIds.add(scanId);
    return true;
  }

  isScanTampered(scanId: number): boolean {
    return this.tamperedScanIds.has(scanId);
  }

  private levelForPct(pct: number, thresholds?: AnyRec): string {
    const crit = Number(thresholds?.critical ?? 75);
    const high = Number(thresholds?.high ?? 50);
    const med = Number(thresholds?.medium ?? 25);
    if (pct >= crit) return "Critical";
    if (pct >= high) return "High";
    if (pct >= med) return "Medium";
    return "Low";
  }

  private recomputeAssessmentVerification(assess: AnyRec, dismissedIds: Set<string>, thresholds?: AnyRec) {
    const rules: AnyRec[] = Array.isArray(assess.rules) ? assess.rules : [];
    let applicableW = 0;
    let triggeredW = 0;
    const confirmed: string[] = [];
    for (const r of rules) {
      const w = Number(r.weight ?? 0);
      if (r.applicable !== false) applicableW += w;
      if (r.triggered) {
        if (!dismissedIds.has(String(r.id))) {
          triggeredW += w;
          confirmed.push(String(r.id));
        }
      }
    }
    const pct = applicableW > 0 ? Math.round((triggeredW / applicableW) * 1000) / 10 : 0;
    return {
      pct,
      level: this.levelForPct(pct, thresholds),
      confirmed,
    };
  }

  async handleRequest(
    method: "GET" | "POST",
    path: string,
    opts?: {
      params?: { path?: AnyRec; query?: AnyRec };
      body?: AnyRec;
      headers?: Record<string, string>;
    }
  ): Promise<{ data?: any; error?: any; status: number }> {
    const c = await this.load();
    const pathParams = opts?.params?.path ?? {};
    const query = opts?.params?.query ?? {};
    const body = opts?.body ?? {};
    const actorName = opts?.headers?.["X-Actor-Name"] || "Inspector Demo";
    const actorRole = (opts?.headers?.["X-Actor-Role"] || "analyst").toLowerCase();

    // --- Health & Meta ---
    if (path === "/health") {
      return { status: 200, data: { status: "ok", service: "cybertrace-demo", offline_mode: true, demo_mode: true } };
    }
    if (path === "/demo-meta") {
      return { status: 200, data: c.snapshotMeta };
    }

    // --- Complaints & Upload ---
    if (path === "/complaints" && method === "GET") {
      let rows = [...c.complaints];
      if (query.district) {
        rows = rows.filter((r) => r.district.toLowerCase() === String(query.district).toLowerCase());
      }
      if (query.category) {
        rows = rows.filter((r) => r.category_reported.toLowerCase() === String(query.category).toLowerCase());
      }
      if (query.status) {
        rows = rows.filter((r) => r.status.toLowerCase() === String(query.status).toLowerCase());
      }
      if (query.search) {
        const q = String(query.search).toLowerCase();
        rows = rows.filter(
          (r) =>
            r.complaint_ref.toLowerCase().includes(q) ||
            r.crime_additional_info.toLowerCase().includes(q) ||
            r.district.toLowerCase().includes(q)
        );
      }
      const total = rows.length;
      const offset = Number(query.offset ?? 0);
      const limit = Number(query.limit ?? 50);
      const sliced = rows.slice(offset, offset + limit).map((r) => ({
        ...r,
        indicator_count: c.indicators.filter((i) => i.complaint_id === r.id).length,
      }));
      const districts = Array.from(new Set(c.complaints.map((r) => r.district))).sort();
      const categories = Array.from(new Set(c.complaints.map((r) => r.category_reported))).sort();
      return {
        status: 200,
        data: { items: sliced, total, limit, offset, districts, categories },
      };
    }

    if (path === "/complaints/{complaint_id}" && method === "GET") {
      const cid = Number(pathParams.complaint_id);
      const row = c.complaints.find((r) => r.id === cid);
      if (!row) return { status: 404, error: { detail: "Complaint not found" } };
      return {
        status: 200,
        data: {
          ...row,
          indicator_count: c.indicators.filter((i) => i.complaint_id === cid).length,
        },
      };
    }

    if (path === "/complaints/{complaint_id}/indicators" && method === "GET") {
      const cid = Number(pathParams.complaint_id);
      const comp = c.complaints.find((r) => r.id === cid);
      if (!comp) return { status: 404, error: { detail: "Complaint not found" } };
      const items = c.indicators.filter((i) => i.complaint_id === cid);
      return {
        status: 200,
        data: {
          complaint_id: cid,
          complaint_ref: comp.complaint_ref,
          extraction_mode: comp.extraction_mode ?? "regex_fallback",
          fallback_used: c.snapshotMeta.extraction_fallback_used,
          fallback_reason: c.snapshotMeta.extraction_fallback_reason,
          items,
          total: items.length,
        },
      };
    }

    if (path === "/complaints/{complaint_id}/related" && method === "GET") {
      const cid = Number(pathParams.complaint_id);
      const rel = c.related[String(cid)];
      if (rel) return { status: 200, data: rel };
      return { status: 200, data: { complaint_id: cid, related: [], total: 0 } };
    }

    if (path === "/upload/preview" && method === "POST") {
      await sleep(350);
      const sampleRows = (c.complaints ?? []).slice(0, 5).map((r) => ({
        complaint_ref: r.complaint_ref ?? "TN-SAMPLE",
        district: r.district ?? "Chennai",
        category_reported: r.category_reported ?? "Cyber Fraud",
        crime_additional_info: r.crime_additional_info ?? "",
        amount_lost: r.amount_lost ?? null,
        incident_date: r.incident_date ?? null,
      }));
      return {
        status: 200,
        data: {
          filename: "sample_ncrp_tn_demo.csv",
          file_type: "csv",
          total_rows: (c.complaints ?? []).length,
          is_valid: true,
          detected_columns: [
            "Complaint ID",
            "District",
            "Category",
            "Crime Additional Information",
            "Amount Lost",
            "Incident Date",
          ],
          missing_columns: [],
          validation_errors: [],
          preview_rows: sampleRows,
          demo_recorded: true,
        },
      };
    }

    if (path === "/upload/commit" && method === "POST") {
      await sleep(450);
      this.extraUploadedCount += 1;
      return {
        status: 200,
        data: {
          batch_id: 100 + this.extraUploadedCount,
          filename: "sample_ncrp_tn_demo.csv",
          inserted_count: 0,
          skipped_duplicates: c.complaints.length,
          total_rows: c.complaints.length,
          message: "Recorded demo batch loaded (synthetic dataset already active in memory).",
        },
      };
    }

    // --- Extraction ---
    if (path === "/analyze" && method === "POST") {
      await sleep(550);
      const ids: number[] = Array.isArray(body.complaint_ids) ? body.complaint_ids : [];
      const targetIds = ids.length > 0 ? ids : c.complaints.slice(0, 5).map((r) => r.id);
      const matched = c.indicators.filter((i) => targetIds.includes(i.complaint_id));
      const perType: Record<string, number> = {};
      for (const m of matched) {
        perType[m.indicator_type] = (perType[m.indicator_type] ?? 0) + 1;
      }
      return {
        status: 200,
        data: {
          job_id: "demo-recorded-extract",
          status: c.snapshotMeta.extraction_fallback_used ? "completed_with_fallback" : "completed",
          analyzed_count: targetIds.length,
          total_indicators: matched.length,
          fallback_used: c.snapshotMeta.extraction_fallback_used,
          fallback_reason: c.snapshotMeta.extraction_fallback_reason,
          per_type_counts: perType,
          results: targetIds.map((cid) => ({
            complaint_id: cid,
            complaint_ref: c.complaints.find((x) => x.id === cid)?.complaint_ref ?? `TN-${cid}`,
            indicator_count: matched.filter((m) => m.complaint_id === cid).length,
            extraction_mode: c.snapshotMeta.extraction_fallback_used ? "regex_fallback" : "hybrid_llm",
            fallback_used: c.snapshotMeta.extraction_fallback_used,
            fallback_reason: c.snapshotMeta.extraction_fallback_reason,
            per_type_counts: perType,
          })),
        },
      };
    }

    if (path === "/indicators" && method === "GET") {
      let items = [...c.indicators];
      if (query.indicator_type) {
        items = items.filter((i) => i.indicator_type === query.indicator_type);
      }
      if (query.source) {
        items = items.filter((i) => i.source === query.source || (i.sources || []).includes(query.source));
      }
      if (query.search) {
        const q = String(query.search).toLowerCase();
        items = items.filter((i) => i.normalized_value.toLowerCase().includes(q));
      }
      return { status: 200, data: { items: items.slice(0, 200), total: items.length } };
    }

    // --- Graph, Campaigns, Lookalikes ---
    if (path === "/graph" && method === "GET") {
      let nodes = [...(c.graph.nodes ?? [])];
      let edges = [...(c.graph.edges ?? [])];
      if (query.campaign) {
        edges = edges.filter((e) => String(e.campaign_name || e.campaign_id || "") === String(query.campaign));
        const keepIds = new Set<string>();
        edges.forEach((e) => {
          keepIds.add(e.source);
          keepIds.add(e.target);
        });
        nodes = nodes.filter((n) => keepIds.has(n.id));
      }
      if (query.node_type) {
        nodes = nodes.filter((n) => n.node_type === query.node_type);
        const keepIds = new Set(nodes.map((n) => n.id));
        edges = edges.filter((e) => keepIds.has(e.source) && keepIds.has(e.target));
      }
      if (query.min_weight) {
        const mw = Number(query.min_weight);
        edges = edges.filter((e) => Number(e.weight ?? 0) >= mw);
      }
      if (query.relation_type) {
        edges = edges.filter((e) => e.edge_type === query.relation_type);
      }
      return { status: 200, data: { ...c.graph, nodes, edges } };
    }

    if (path === "/correlate" && method === "POST") {
      await sleep(400);
      return {
        status: 200,
        data: {
          status: "completed",
          edge_count: (c.graph.edges ?? []).length,
          campaign_count: c.campaigns.length,
          lookalike_count: (c.lookalikes.matches ?? []).length,
          campaigns: c.campaigns,
        },
      };
    }

    if (path === "/campaigns" && method === "GET") {
      return { status: 200, data: { campaigns: c.campaigns, total: c.campaigns.length } };
    }
    if (path === "/campaigns/{campaign_id}" && method === "GET") {
      const id = Number(pathParams.campaign_id);
      const found = c.campaigns.find((x) => x.id === id);
      return found ? { status: 200, data: found } : { status: 404, error: { detail: "Campaign not found" } };
    }
    if (path === "/lookalikes" && method === "GET") {
      return { status: 200, data: c.lookalikes };
    }
    if (path === "/domains/{domain}/status" && method === "GET") {
      const dom = String(pathParams.domain).toLowerCase();
      return {
        status: 200,
        data: c.domainStatus[dom] ?? {
          domain: dom,
          status: "New",
          source: "Local Catalog",
          reason: "Not in local catalog",
          reliability: "medium",
        },
      };
    }

    // --- Scans & Integrity (Browser Web Crypto SHA-256) ---
    if (path === "/scans" && method === "GET") {
      return { status: 200, data: { items: c.scans, scans: c.scans, total: c.scans.length } };
    }
    if (path === "/scans/{scan_id}" && method === "GET") {
      const sid = Number(pathParams.scan_id);
      const s = c.scans.find((x) => x.id === sid);
      return s ? { status: 200, data: s } : { status: 404, error: { detail: "Scan not found" } };
    }
    if (path === "/scan" && method === "POST") {
      await sleep(600);
      return {
        status: 200,
        data: {
          scanned_count: c.scans.length,
          succeeded_count: c.scans.filter((s) => !s.failure_reason).length,
          failed_count: c.scans.filter((s) => !!s.failure_reason).length,
          scans: c.scans,
        },
      };
    }
    if (path === "/scans/{scan_id}/verify-integrity" && method === "POST") {
      const sid = Number(pathParams.scan_id);
      const s = c.scans.find((x) => x.id === sid);
      if (!s) return { status: 404, error: { detail: "Scan not found" } };
      const artifacts: AnyRec[] = [];
      let overall = "no_artifacts";
      if (s.has_screenshot && s.screenshot_sha256) {
        const resp = await fetch(demoAssetUrl(`/demo-data/screenshots/scan_${sid}.png`));
        let buf = await resp.arrayBuffer();
        if (this.tamperedScanIds.has(sid)) {
          // Flip bytes in memory to simulate tampering
          const bytes = new Uint8Array(buf.slice(0));
          bytes[0] = bytes[0] ^ 0xff;
          bytes[1] = bytes[1] ^ 0xff;
          buf = bytes.buffer;
        }
        const actual = await sha256HexBrowser(buf);
        const match = actual === s.screenshot_sha256;
        overall = match ? "verified" : "mismatch";
        artifacts.push({
          artifact_type: "screenshot",
          file_path: `/demo-data/screenshots/scan_${sid}.png`,
          expected_sha256: s.screenshot_sha256,
          actual_sha256: actual,
          status: match ? "match" : "mismatch",
        });
      }
      return {
        status: 200,
        data: {
          scan_id: sid,
          overall_status: overall,
          checked_at: new Date().toISOString(),
          artifacts,
        },
      };
    }

    // --- Domain Intel, Blacklist, Payments, Infra ---
    if (path === "/domains/{domain}/intel" && method === "GET") {
      const dom = String(pathParams.domain).toLowerCase();
      return c.domainIntel[dom]
        ? { status: 200, data: c.domainIntel[dom] }
        : { status: 404, error: { detail: `No fixture domain intel for ${dom}` } };
    }
    if (path === "/domains/{domain}/refresh-intel" && method === "POST") {
      await sleep(300);
      const dom = String(pathParams.domain).toLowerCase();
      return c.domainIntel[dom]
        ? { status: 200, data: c.domainIntel[dom] }
        : { status: 404, error: { detail: `No fixture domain intel for ${dom}` } };
    }
    if (path === "/domains/{domain}/blacklist" && method === "GET") {
      const dom = String(pathParams.domain).toLowerCase();
      return {
        status: 200,
        data: c.blacklist[dom] ?? {
          domain: dom,
          status: "Unknown",
          source: "Local Fixture",
          reliability: "medium",
          category: null,
          previous_complaints: 0,
          previous_takedown: false,
          related_blacklisted_domains: [],
        },
      };
    }
    if (path === "/domains/{domain}/history" && method === "GET") {
      const dom = String(pathParams.domain).toLowerCase();
      return {
        status: 200,
        data: c.domainHistory[dom] ?? { domain: dom, events: [] },
      };
    }
    if (path === "/scans/{scan_id}/payment" && method === "GET") {
      const sid = String(pathParams.scan_id);
      return c.payments[sid]
        ? { status: 200, data: c.payments[sid] }
        : { status: 404, error: { detail: "Payment intel not found" } };
    }
    if (path === "/infrastructure/clusters" && method === "GET") {
      return { status: 200, data: c.infraClusters };
    }

    // --- Risk Assessments, Records, Rules ---
    if (path === "/assessments" && method === "GET") {
      const items = c.assessments.map((a) => {
        const v = this.verifications.get(a.id);
        return v ? { ...a, verification_status: v.decision } : a;
      });
      return { status: 200, data: { items, assessments: items, total: items.length } };
    }
    if (path === "/assessments/{assessment_id}" && method === "GET") {
      const aid = Number(pathParams.assessment_id);
      const a = c.assessments.find((x) => x.id === aid);
      if (!a) return { status: 404, error: { detail: "Assessment not found" } };
      const v = this.verifications.get(aid);
      return { status: 200, data: v ? { ...a, verification_status: v.decision } : a };
    }
    if (path === "/assess/{scan_id}" && method === "POST") {
      await sleep(400);
      const sid = Number(pathParams.scan_id);
      const a = c.assessments.find((x) => x.scan_id === sid);
      return a ? { status: 200, data: a } : { status: 404, error: { detail: "Assessment not found" } };
    }
    if (path === "/records" && method === "GET") {
      const recs = c.records.map((r) => {
        const v = this.verifications.get(r.assessment_id);
        if (!v) return r;
        return {
          ...r,
          human_verification: v.decision,
          fraud_type: v.final_category || r.fraud_type,
          reviewer_remarks: v.remarks || r.reviewer_remarks,
        };
      });
      return { status: 200, data: { items: recs, records: recs, total: recs.length } };
    }
    if (path === "/config/risk-rules" && method === "GET") {
      return { status: 200, data: c.riskRules };
    }

    // --- Module 7: Human Verification (In-memory stateful) ---
    if (path === "/queue" && method === "GET") {
      let items = c.assessments.map((a) => {
        const v = this.verifications.get(a.id);
        const comp = c.complaints.find((x) => x.id === a.complaint_id);
        const scan = c.scans.find((s) => s.id === a.scan_id);
        return {
          assessment_id: a.id,
          scan_id: a.scan_id,
          complaint_id: a.complaint_id,
          complaint_ref: comp?.complaint_ref ?? null,
          district: comp?.district ?? null,
          domain: a.domain,
          url: a.url,
          ai_website_type: a.ai_website_type,
          ai_confidence: a.ai_confidence,
          ai_risk_percentage: a.red_flag_percentage,
          ai_risk_level: a.risk_level,
          recommended_action: a.recommended_action,
          verification_status: v?.decision ?? "Pending",
          final_category: v?.final_category ?? null,
          verified_risk_percentage: v?.verified_risk_percentage ?? null,
          verified_risk_level: v?.verified_risk_level ?? null,
          supervisor_approved: Boolean(v?.supervisor_approved),
          red_flag_count: a.number_of_red_flags,
          has_screenshot: Boolean(scan?.has_screenshot),
          computed_at: a.computed_at,
        };
      });
      if (query.status) {
        items = items.filter((i) => i.verification_status.toLowerCase() === String(query.status).toLowerCase());
      }
      if (query.district) {
        items = items.filter((i) => i.district && i.district.toLowerCase() === String(query.district).toLowerCase());
      }
      if (query.website_type) {
        items = items.filter((i) => i.ai_website_type.toLowerCase() === String(query.website_type).toLowerCase());
      }
      items.sort((a, b) => b.ai_risk_percentage - a.ai_risk_percentage);
      return { status: 200, data: items };
    }

    if (path === "/verify/{assessment_id}" && method === "GET") {
      const aid = Number(pathParams.assessment_id);
      const a = c.assessments.find((x) => x.id === aid);
      if (!a) return { status: 404, error: { detail: "Assessment not found" } };
      const v = this.verifications.get(aid);
      const defaultConfirmed = (a.rules ?? []).filter((r: AnyRec) => r.triggered).map((r: AnyRec) => r.id);
      return {
        status: 200,
        data: v ?? {
          assessment_id: aid,
          complaint_id: a.complaint_id,
          domain: a.domain,
          decision: "Pending",
          final_category: null,
          remarks: null,
          confirmed_flag_ids: defaultConfirmed,
          dismissed_flag_ids: [],
          ai_risk_percentage: a.red_flag_percentage,
          ai_risk_level: a.risk_level,
          ai_website_type: a.ai_website_type,
          ai_confidence: a.ai_confidence,
          verified_risk_percentage: null,
          verified_risk_level: null,
          evidence_refs: [],
          supervisor_approved: false,
          supervisor_approved_by: null,
          supervisor_approved_at: null,
          verified_by: null,
          verified_at: null,
        },
      };
    }

    if (path === "/verify/{assessment_id}" && method === "POST") {
      const aid = Number(pathParams.assessment_id);
      const a = c.assessments.find((x) => x.id === aid);
      if (!a) return { status: 404, error: { detail: "Assessment not found" } };

      const decision = String(body.decision || "");
      const remarks = String(body.remarks || "").trim();
      const existing = this.verifications.get(aid);
      const now = new Date().toISOString();

      if (decision === "ApproveNotice") {
        if (actorRole !== "supervisor" && actorRole !== "admin") {
          return {
            status: 403,
            error: { detail: "Only a supervisor or admin can approve an assessment for notice generation." },
          };
        }
        if (!existing || !["Confirmed", "Modified"].includes(existing.decision)) {
          return {
            status: 400,
            error: { detail: "Only Confirmed or Modified verifications can be approved for notice generation." },
          };
        }
        const updated = {
          ...existing,
          supervisor_approved: true,
          supervisor_approved_by: actorName,
          supervisor_approved_at: now,
          remarks: remarks ? `${existing.remarks || ""}\n[Supervisor Approval] ${remarks}`.trim() : existing.remarks,
        };
        this.verifications.set(aid, updated);
        const hist = this.verificationHistory.get(aid) ?? [];
        hist.push({
          id: hist.length + 1,
          assessment_id: aid,
          actor: actorName,
          actor_role: actorRole,
          action: "supervisor_approve_notice",
          previous_state: existing,
          new_state: updated,
          remarks: remarks || null,
          created_at: now,
        });
        this.verificationHistory.set(aid, hist);
        return { status: 200, data: updated };
      }

      if (["Rejected", "Modified", "False Positive"].includes(decision) && remarks.length < 10) {
        return {
          status: 400,
          error: { detail: `Remarks of at least 10 characters are required for '${decision}'.` },
        };
      }
      if (decision === "Modified" && !String(body.final_category || "").trim()) {
        return { status: 400, error: { detail: "A new final_category must be chosen when decision is 'Modified'." } };
      }

      const finalCat =
        decision === "Confirmed"
          ? a.ai_website_type
          : decision === "Modified"
          ? String(body.final_category).trim()
          : decision === "False Positive"
          ? "Benign"
          : null;

      const dismissed = new Set<string>(existing?.dismissed_flag_ids ?? []);
      const recomp = this.recomputeAssessmentVerification(a, dismissed, c.riskRules?.thresholds);
      const updated = {
        assessment_id: aid,
        complaint_id: a.complaint_id,
        domain: a.domain,
        decision,
        final_category: finalCat,
        remarks: remarks || existing?.remarks || null,
        confirmed_flag_ids: recomp.confirmed,
        dismissed_flag_ids: Array.from(dismissed),
        ai_risk_percentage: a.red_flag_percentage,
        ai_risk_level: a.risk_level,
        ai_website_type: a.ai_website_type,
        ai_confidence: a.ai_confidence,
        verified_risk_percentage: recomp.pct,
        verified_risk_level: recomp.level,
        evidence_refs: [`scan:${a.scan_id}`],
        supervisor_approved: ["Confirmed", "Modified"].includes(decision) ? Boolean(existing?.supervisor_approved) : false,
        supervisor_approved_by: existing?.supervisor_approved_by ?? null,
        supervisor_approved_at: existing?.supervisor_approved_at ?? null,
        verified_by: actorName,
        verified_at: now,
      };
      this.verifications.set(aid, updated);
      const hist = this.verificationHistory.get(aid) ?? [];
      hist.push({
        id: hist.length + 1,
        assessment_id: aid,
        actor: actorName,
        actor_role: actorRole,
        action: `verify_${decision.toLowerCase().replace(/\s+/g, "_")}`,
        previous_state: existing ?? null,
        new_state: updated,
        remarks: remarks || null,
        created_at: now,
      });
      this.verificationHistory.set(aid, hist);
      return { status: 200, data: updated };
    }

    if (path === "/verify/{assessment_id}/flags" && method === "POST") {
      const aid = Number(pathParams.assessment_id);
      const a = c.assessments.find((x) => x.id === aid);
      if (!a) return { status: 404, error: { detail: "Assessment not found" } };
      const existing = this.verifications.get(aid);
      const dismissed = new Set<string>((body.dismissed_flag_ids ?? []).map(String));
      const recomp = this.recomputeAssessmentVerification(a, dismissed, c.riskRules?.thresholds);
      const now = new Date().toISOString();
      const updated = {
        assessment_id: aid,
        complaint_id: a.complaint_id,
        domain: a.domain,
        decision: existing?.decision ?? "Pending",
        final_category: existing?.final_category ?? null,
        remarks: String(body.remarks || "").trim() || existing?.remarks || null,
        confirmed_flag_ids: recomp.confirmed,
        dismissed_flag_ids: Array.from(dismissed),
        ai_risk_percentage: a.red_flag_percentage,
        ai_risk_level: a.risk_level,
        ai_website_type: a.ai_website_type,
        ai_confidence: a.ai_confidence,
        verified_risk_percentage: recomp.pct,
        verified_risk_level: recomp.level,
        evidence_refs: existing?.evidence_refs ?? [],
        supervisor_approved: Boolean(existing?.supervisor_approved),
        supervisor_approved_by: existing?.supervisor_approved_by ?? null,
        supervisor_approved_at: existing?.supervisor_approved_at ?? null,
        verified_by: actorName,
        verified_at: now,
      };
      this.verifications.set(aid, updated);
      const hist = this.verificationHistory.get(aid) ?? [];
      hist.push({
        id: hist.length + 1,
        assessment_id: aid,
        actor: actorName,
        actor_role: actorRole,
        action: "update_flag_confirmations",
        previous_state: existing ?? null,
        new_state: updated,
        remarks: updated.remarks,
        created_at: now,
      });
      this.verificationHistory.set(aid, hist);
      return { status: 200, data: updated };
    }

    if (path === "/verifications/{assessment_id}/history" && method === "GET") {
      const aid = Number(pathParams.assessment_id);
      return { status: 200, data: this.verificationHistory.get(aid) ?? [] };
    }

    // --- Module 8: Evidence, Timeline, Notices ---
    if (path === "/evidence" && method === "GET") {
      return { status: 200, data: c.evidence };
    }
    if (path === "/evidence/verify-vault" && method === "POST") {
      if (this.tamperedScanIds.size > 0) {
        const firstSid = Array.from(this.tamperedScanIds)[0];
        const ev = c.evidence.find((e) => e.scan_id === firstSid && e.artifact_type === "screenshot");
        return {
          status: 200,
          data: {
            valid: false,
            total_records: c.evidence.length,
            checked_records: c.evidence.length,
            first_broken_link: {
              evidence_id: ev?.id ?? 1,
              reason: "file_hash_mismatch",
              detail: `Simulated tampering detected in browser memory on scan #${firstSid} screenshot.`,
            },
            issues: [],
            checked_at: new Date().toISOString(),
          },
        };
      }
      return {
        status: 200,
        data: { ...c.vaultCheck, checked_at: new Date().toISOString() },
      };
    }

    if (path === "/timeline/{website_id}" && method === "GET") {
      const wid = String(pathParams.website_id);
      return {
        status: 200,
        data: c.timelines[wid] ?? { website_id: Number(wid), domain: "unknown", events: [] },
      };
    }

    if (path === "/notices" && method === "GET") {
      const list = [...this.notices];
      if (c.sampleNotice && list.length === 0) {
        list.push(c.sampleNotice);
      }
      return { status: 200, data: list };
    }

    if (path === "/notice/{assessment_id}" && method === "POST") {
      if (actorRole !== "supervisor" && actorRole !== "admin") {
        return {
          status: 403,
          error: { detail: "Only a supervisor or admin may generate draft Section 79(3)(b) notices." },
        };
      }
      const aid = Number(pathParams.assessment_id);
      const a = c.assessments.find((x) => x.id === aid);
      if (!a) return { status: 404, error: { detail: "Assessment not found" } };
      const v = this.verifications.get(aid);
      if (!v || !["Confirmed", "Modified"].includes(v.decision)) {
        return {
          status: 400,
          error: { detail: "Notice generation blocked: assessment must be Confirmed or Modified by a human reviewer." },
        };
      }
      if (!v.supervisor_approved) {
        return {
          status: 400,
          error: { detail: "Notice generation blocked: supervisor approval is required before generating a draft notice." },
        };
      }
      const scan = c.scans.find((s) => s.id === a.scan_id);
      const confirmedSet = new Set<string>(v.confirmed_flag_ids ?? []);
      const confirmedFlags = (a.rules ?? []).filter(
        (r: AnyRec) => r.triggered && confirmedSet.has(String(r.id))
      );
      const notice = {
        id: (this.notices.length ? this.notices[0].id : 1) + 1,
        assessment_id: aid,
        complaint_id: a.complaint_id,
        domain: a.domain,
        verified_category: v.final_category || a.ai_website_type,
        intermediary: body.intermediary || "[Intermediary Placeholder]",
        format: "pdf",
        file_sha256: c.sampleNotice?.file_sha256 ?? "demo-sample-pdf-sha256",
        evidence_sha256: scan?.screenshot_sha256 ?? "N/A",
        confirmed_flags_json: confirmedFlags,
        generated_by: actorName,
        created_at: new Date().toISOString(),
      };
      this.notices = [notice, ...this.notices];
      return { status: 200, data: notice };
    }

    return { status: 404, error: { detail: `Demo route not mapped: ${method} ${path}` } };
  }
}

export const demoStore = new DemoStore();
