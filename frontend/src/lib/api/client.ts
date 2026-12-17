import createClient from "openapi-fetch";
import type { components, paths } from "./schema";
import { BASE_PATH, demoAssetUrl, demoStore } from "../demo-store";

export const IS_DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "true";

export const API_BASE_URL = IS_DEMO_MODE
  ? ""
  : (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000");

export function getScreenshotUrl(scanId: number): string {
  if (IS_DEMO_MODE) {
    return demoAssetUrl(`/demo-data/screenshots/scan_${scanId}.png`);
  }
  return `${API_BASE_URL}/scans/${scanId}/screenshot`;
}

export function getExportUrl(
  fmt: "csv" | "xlsx",
  params?: URLSearchParams
): string {
  if (IS_DEMO_MODE) {
    return demoAssetUrl(
      `/demo-data/exports/cybertrace_consolidated_records.${fmt}`
    );
  }
  const qs = params ? params.toString() : `format=${fmt}`;
  return `${API_BASE_URL}/export?${qs}`;
}

export function getNoticeFileUrl(noticeId: number, fmt = "pdf"): string {
  if (IS_DEMO_MODE) {
    return demoAssetUrl(`/demo-data/notices/sample_draft_notice.pdf`);
  }
  return `${API_BASE_URL}/notices/${noticeId}/file?format=${fmt}`;
}

function matchPathTemplate(
  rawUrlPath: string
): { template: string; pathParams: Record<string, string> } {
  const clean = rawUrlPath.split("?")[0];
  const patterns: Array<{ regex: RegExp; template: string; keys: string[] }> = [
    { regex: /^\/complaints\/([^/]+)\/indicators$/, template: "/complaints/{complaint_id}/indicators", keys: ["complaint_id"] },
    { regex: /^\/complaints\/([^/]+)\/related$/, template: "/complaints/{complaint_id}/related", keys: ["complaint_id"] },
    { regex: /^\/complaints\/([^/]+)$/, template: "/complaints/{complaint_id}", keys: ["complaint_id"] },
    { regex: /^\/campaigns\/([^/]+)$/, template: "/campaigns/{campaign_id}", keys: ["campaign_id"] },
    { regex: /^\/domains\/([^/]+)\/status$/, template: "/domains/{domain}/status", keys: ["domain"] },
    { regex: /^\/domains\/([^/]+)\/intel$/, template: "/domains/{domain}/intel", keys: ["domain"] },
    { regex: /^\/domains\/([^/]+)\/refresh-intel$/, template: "/domains/{domain}/refresh-intel", keys: ["domain"] },
    { regex: /^\/domains\/([^/]+)\/blacklist$/, template: "/domains/{domain}/blacklist", keys: ["domain"] },
    { regex: /^\/domains\/([^/]+)\/history$/, template: "/domains/{domain}/history", keys: ["domain"] },
    { regex: /^\/scans\/([^/]+)\/verify-integrity$/, template: "/scans/{scan_id}/verify-integrity", keys: ["scan_id"] },
    { regex: /^\/scans\/([^/]+)\/payment$/, template: "/scans/{scan_id}/payment", keys: ["scan_id"] },
    { regex: /^\/scans\/([^/]+)$/, template: "/scans/{scan_id}", keys: ["scan_id"] },
    { regex: /^\/assessments\/([^/]+)$/, template: "/assessments/{assessment_id}", keys: ["assessment_id"] },
    { regex: /^\/assess\/([^/]+)$/, template: "/assess/{scan_id}", keys: ["scan_id"] },
    { regex: /^\/verify\/([^/]+)\/flags$/, template: "/verify/{assessment_id}/flags", keys: ["assessment_id"] },
    { regex: /^\/verify\/([^/]+)$/, template: "/verify/{assessment_id}", keys: ["assessment_id"] },
    { regex: /^\/verifications\/([^/]+)\/history$/, template: "/verifications/{assessment_id}/history", keys: ["assessment_id"] },
    { regex: /^\/timeline\/([^/]+)$/, template: "/timeline/{website_id}", keys: ["website_id"] },
    { regex: /^\/notice\/([^/]+)$/, template: "/notice/{assessment_id}", keys: ["assessment_id"] },
  ];
  for (const p of patterns) {
    const m = clean.match(p.regex);
    if (m) {
      const pathParams: Record<string, string> = {};
      p.keys.forEach((k, idx) => {
        pathParams[k] = decodeURIComponent(m[idx + 1]);
      });
      return { template: p.template, pathParams };
    }
  }
  return { template: clean, pathParams: {} };
}

export async function apiFetch(
  path: string,
  init?: RequestInit
): Promise<{ ok: boolean; status: number; json: () => Promise<any> }> {
  if (!IS_DEMO_MODE) {
    const res = await fetch(`${API_BASE_URL}${path}`, init);
    return res;
  }
  const method = ((init?.method || "GET").toUpperCase() === "POST" ? "POST" : "GET") as "GET" | "POST";
  const { template, pathParams } = matchPathTemplate(path);
  const query: Record<string, string> = {};
  const qIdx = path.indexOf("?");
  if (qIdx >= 0) {
    new URLSearchParams(path.slice(qIdx + 1)).forEach((v, k) => {
      query[k] = v;
    });
  }
  let parsedBody: any = {};
  if (typeof init?.body === "string") {
    try {
      parsedBody = JSON.parse(init.body);
    } catch {
      parsedBody = {};
    }
  }
  const headers: Record<string, string> = {};
  if (init?.headers && typeof init.headers === "object" && !Array.isArray(init.headers)) {
    Object.entries(init.headers as Record<string, string>).forEach(([k, v]) => {
      headers[k] = v;
    });
  }
  const res = await demoStore.handleRequest(method, template, {
    params: { path: pathParams, query },
    body: parsedBody,
    headers,
  });
  return {
    ok: res.status >= 200 && res.status < 300,
    status: res.status,
    json: async () => (res.error ? res.error : res.data),
  };
}

export function getApiClient(actor?: { name: string; role: string }) {
  const headers = actor
    ? {
        "X-Actor-Name": actor.name,
        "X-Actor-Role": actor.role,
      }
    : undefined;

  if (IS_DEMO_MODE) {
    return {
      GET: (path: string, opts?: any) =>
        demoStore.handleRequest("GET", path, { ...opts, headers }),
      POST: (path: string, opts?: any) =>
        demoStore.handleRequest("POST", path, { ...opts, headers }),
      PUT: (path: string, opts?: any) =>
        demoStore.handleRequest("POST", path, { ...opts, headers }),
    } as unknown as ReturnType<typeof createClient<paths>>;
  }

  return createClient<paths>({
    baseUrl: API_BASE_URL,
    headers,
  });
}

export { BASE_PATH };

export type ComplaintListItem = components["schemas"]["ComplaintListItem"];
export type ComplaintListResponse = components["schemas"]["ComplaintListResponse"];
export type ComplaintDetailResponse = components["schemas"]["ComplaintDetailResponse"];
export type UploadPreviewResponse = components["schemas"]["UploadPreviewResponse"];
export type UploadCommitResponse = components["schemas"]["UploadCommitResponse"];
export type AnalyzeRequest = components["schemas"]["AnalyzeRequest"];
export type AnalyzeResponse = components["schemas"]["AnalyzeResponse"];
export type IndicatorOut = components["schemas"]["IndicatorOut"];
export type IndicatorListResponse = components["schemas"]["IndicatorListResponse"];
export type ComplaintIndicatorsResponse =
  components["schemas"]["ComplaintIndicatorsResponse"];

export type GraphNode = components["schemas"]["GraphNode"];
export type GraphEdge = components["schemas"]["GraphEdge"];
export type GraphResponse = components["schemas"]["GraphResponse"];
export type CampaignOut = components["schemas"]["CampaignOut"];
export type CampaignListResponse = components["schemas"]["CampaignListResponse"];
export type CorrelateResponse = components["schemas"]["CorrelateResponse"];
export type DomainStatusResponse = components["schemas"]["DomainStatusResponse"];
export type LookalikeMatch = components["schemas"]["LookalikeMatch"];
export type LookalikeListResponse = components["schemas"]["LookalikeListResponse"];
export type RelatedComplaintsResponse =
  components["schemas"]["RelatedComplaintsResponse"];

export type WebsiteScanOut = components["schemas"]["WebsiteScanOut"];
export type ScanRequest = components["schemas"]["ScanRequest"];
export type ScanBatchResponse = components["schemas"]["ScanBatchResponse"];
export type ScanListResponse = components["schemas"]["ScanListResponse"];
export type VerifyIntegrityResponse =
  components["schemas"]["VerifyIntegrityResponse"];

export type DomainIntelResponse = components["schemas"]["DomainIntelResponse"];
export type DomainHistoryResponse = components["schemas"]["DomainHistoryResponse"];
export type BlacklistStatusResponse =
  components["schemas"]["BlacklistStatusResponse"];
export type PaymentIntelResponse = components["schemas"]["PaymentIntelResponse"];
export type PaymentRedFlagResult = components["schemas"]["PaymentRedFlagResult"];
export type InfrastructureClusterOut =
  components["schemas"]["InfrastructureClusterOut"];
export type InfrastructureClustersResponse =
  components["schemas"]["InfrastructureClustersResponse"];

export type EvaluatedRiskRule = components["schemas"]["EvaluatedRiskRule"];
export type RiskAssessmentOut = components["schemas"]["RiskAssessmentOut"];
export type AssessmentListResponse =
  components["schemas"]["AssessmentListResponse"];
export type ConsolidatedRecordRow =
  components["schemas"]["ConsolidatedRecordRow"];
export type ConsolidatedRecordsResponse =
  components["schemas"]["ConsolidatedRecordsResponse"];
export type RiskRulesConfigPayload =
  components["schemas"]["RiskRulesConfigPayload"];

export type VerificationQueueItem =
  components["schemas"]["VerificationQueueItem"];
export type VerificationStateOut =
  components["schemas"]["VerificationStateOut"];
export type VerificationHistoryItem =
  components["schemas"]["VerificationHistoryItem"];
