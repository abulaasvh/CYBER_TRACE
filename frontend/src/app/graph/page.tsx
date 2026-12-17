"use client";

import React, { Suspense, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import cytoscape, { type Core } from "cytoscape";
import {
  AlertCircle,
  ExternalLink,
  Globe,
  Info,
  Network,
  RefreshCw,
  Search,
} from "lucide-react";
import {
  getApiClient,
  type GraphEdge,
  type GraphNode,
} from "@/lib/api/client";
import { useActor } from "@/lib/actor";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  StatusBadge,
} from "@/components/common/state-views";

const NODE_STYLE_CONFIG: Record<
  string,
  { color: string; shape: string; label: string }
> = {
  complaint: { color: "#1d4ed8", shape: "round-rectangle", label: "Complaint" },
  payment_id: { color: "#b45309", shape: "diamond", label: "Payment ID / UPI" },
  domain: { color: "#c2410c", shape: "hexagon", label: "Domain" },
  url: { color: "#4338ca", shape: "tag", label: "URL" },
  phone: { color: "#047857", shape: "ellipse", label: "Phone" },
  email: { color: "#475569", shape: "rectangle", label: "Email" },
  handle: { color: "#0284c7", shape: "triangle", label: "Social Handle" },
  ip: { color: "#7e22ce", shape: "pentagon", label: "IP Address" },
};

const LAYOUT_OPTIONS = [
  { value: "cose", label: "Force-Directed (COSE)" },
  { value: "concentric", label: "Concentric" },
  { value: "breadthfirst", label: "Hierarchy (Breadthfirst)" },
  { value: "circle", label: "Circle" },
] as const;

type SelectedItem =
  | { kind: "node"; node: GraphNode }
  | { kind: "edge"; edge: GraphEdge }
  | null;

function GraphWorkspaceInner() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const initialCampaign = searchParams.get("campaign_id") ?? "";

  const { actorName, actorRole } = useActor();
  const queryClient = useQueryClient();
  const cyContainerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);

  const [campaignId, setCampaignId] = useState<string>(initialCampaign);
  const [nodeTypeFilter, setNodeTypeFilter] = useState<string>("");
  const [relationTypeFilter, setRelationTypeFilter] = useState<string>("");
  const [districtFilter, setDistrictFilter] = useState<string>("");
  const [minWeight, setMinWeight] = useState<string>("0");
  const [layoutName, setLayoutName] = useState<string>("cose");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selected, setSelected] = useState<SelectedItem>(null);

  const campaignsQuery = useQuery({
    queryKey: ["campaigns"],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/campaigns");
      if (error || !data) throw new Error("Failed to fetch campaigns.");
      return data;
    },
  });

  const infraClustersQuery = useQuery({
    queryKey: ["infrastructure-clusters"],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/infrastructure/clusters");
      if (error || !data) throw new Error("Failed to fetch infra clusters.");
      return data;
    },
  });

  const complaintsMetaQuery = useQuery({
    queryKey: ["complaints-districts"],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/complaints", {
        params: { query: { limit: 1, offset: 0 } },
      });
      if (error || !data) throw new Error("Failed to fetch districts.");
      return data;
    },
  });

  const graphQuery = useQuery({
    queryKey: [
      "graph",
      campaignId,
      nodeTypeFilter,
      relationTypeFilter,
      districtFilter,
      minWeight,
    ],
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/graph", {
        params: {
          query: {
            campaign_id: campaignId ? Number(campaignId) : undefined,
            node_type: nodeTypeFilter || undefined,
            relation_type: relationTypeFilter || undefined,
            district: districtFilter || undefined,
            min_weight: Number(minWeight) || 0,
          },
        },
      });
      if (error || !data) throw new Error("Failed to load correlation graph.");
      return data;
    },
  });

  const selectedDomainName =
    selected?.kind === "node" && selected.node.node_type === "domain"
      ? selected.node.label
      : null;

  const domainStatusQuery = useQuery({
    queryKey: ["domain-status", selectedDomainName],
    enabled: Boolean(selectedDomainName),
    queryFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.GET("/domains/{domain}/status", {
        params: { path: { domain: selectedDomainName! } },
      });
      if (error || !data) throw new Error("Failed to load domain status.");
      return data;
    },
  });

  const correlateMutation = useMutation({
    mutationFn: async () => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.POST("/correlate");
      if (error || !data) throw new Error("Correlation failed.");
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["graph"] });
      queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      queryClient.invalidateQueries({ queryKey: ["lookalikes"] });
    },
  });

  const scanNodeMutation = useMutation({
    mutationFn: async (targetUrl: string) => {
      const api = getApiClient({ name: actorName, role: actorRole });
      const { data, error } = await api.POST("/scan", {
        body: {
          urls: [targetUrl],
          complaint_ids: [],
          indicator_ids: [],
          scan_all_selected_indicators: false,
        },
      });
      if (error || !data) throw new Error("Scan failed.");
      return data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["scans"] });
      const scanId = data.scans[0]?.id;
      if (scanId) {
        router.push(`/investigation?scan_id=${scanId}`);
      }
    },
  });

  const graphData = graphQuery.data;

  // Build maps for fast lookup on Cytoscape click
  const nodeMap = useMemo(() => {
    const map = new Map<string, GraphNode>();
    for (const n of graphData?.nodes ?? []) map.set(n.id, n);
    return map;
  }, [graphData]);

  const edgeMap = useMemo(() => {
    const map = new Map<string, GraphEdge>();
    for (const e of graphData?.edges ?? []) map.set(e.id, e);
    return map;
  }, [graphData]);

  const connectedEdgesForSelectedNode = useMemo(() => {
    if (selected?.kind !== "node" || !graphData) return [];
    const nid = selected.node.id;
    return graphData.edges.filter((e) => e.source === nid || e.target === nid);
  }, [selected, graphData]);

  useEffect(() => {
    if (!cyContainerRef.current || !graphData || graphData.nodes.length === 0) {
      if (cyRef.current) {
        cyRef.current.destroy();
        cyRef.current = null;
      }
      return;
    }

    const elements = [
      ...graphData.nodes.map((n) => ({
        data: {
          id: n.id,
          label: n.label,
          node_type: n.node_type,
          color: NODE_STYLE_CONFIG[n.node_type]?.color ?? "#334155",
          shape: NODE_STYLE_CONFIG[n.node_type]?.shape ?? "ellipse",
        },
      })),
      ...graphData.edges.map((e) => ({
        data: {
          id: e.id,
          source: e.source,
          target: e.target,
          relation_type: e.relation_type,
          weight: e.weight,
        },
      })),
    ];

    const cy = cytoscape({
      container: cyContainerRef.current,
      elements,
      style: [
        {
          selector: "node",
          style: {
            "background-color": "data(color)",
            shape: "data(shape)" as unknown as cytoscape.Css.NodeShape,
            label: "data(label)",
            "font-size": "10px",
            color: "#0f172a",
            "text-valign": "bottom",
            "text-margin-y": 4,
            "text-background-color": "#ffffff",
            "text-background-opacity": 0.85,
            "text-background-padding": "2px",
            width: 24,
            height: 24,
            "border-width": 1.5,
            "border-color": "#ffffff",
          },
        },
        {
          selector: "node:selected",
          style: {
            "border-width": 3,
            "border-color": "#0f172a",
            width: 30,
            height: 30,
          },
        },
        {
          selector: "node.highlighted",
          style: {
            "border-width": 3,
            "border-color": "#eab308",
            width: 32,
            height: 32,
          },
        },
        {
          selector: "edge",
          style: {
            width: "mapData(weight, 0.4, 1.0, 1.5, 4)",
            "line-color": "#94a3b8",
            "target-arrow-color": "#94a3b8",
            "curve-style": "bezier",
            opacity: 0.78,
          },
        },
        {
          selector: "edge[relation_type = 'lookalike_domain']",
          style: {
            "line-style": "dashed",
            "line-color": "#ea580c",
            width: 2.5,
          },
        },
        {
          selector: "edge[relation_type = 'shared_ip']",
          style: {
            "line-color": "#7e22ce",
            width: 2.5,
          },
        },
        {
          selector: "edge[relation_type = 'shared_nameserver']",
          style: {
            "line-color": "#0d9488",
            width: 2.5,
          },
        },
        {
          selector: "edge[relation_type = 'shared_ssl_cert']",
          style: {
            "line-color": "#be123c",
            width: 3,
          },
        },
        {
          selector: "edge[relation_type = 'shared_registrar_pattern']",
          style: {
            "line-style": "dotted",
            "line-color": "#64748b",
            width: 2,
          },
        },
        {
          selector: "edge[relation_type = 'redirect_or_page_link']",
          style: {
            "line-style": "dashed",
            "line-color": "#2563eb",
            width: 2.5,
          },
        },
        {
          selector: "edge:selected",
          style: {
            "line-color": "#1d4ed8",
            opacity: 1,
            width: 4,
          },
        },
      ],
      layout: {
        name: layoutName,
        animate: false,
      } as cytoscape.LayoutOptions,
    });

    cy.on("tap", "node", (evt) => {
      const node = nodeMap.get(evt.target.id());
      if (node) setSelected({ kind: "node", node });
    });

    cy.on("tap", "edge", (evt) => {
      const edge = edgeMap.get(evt.target.id());
      if (edge) setSelected({ kind: "edge", edge });
    });

    cy.on("tap", (evt) => {
      if (evt.target === cy) setSelected(null);
    });

    cyRef.current = cy;
    (window as unknown as { __cybertraceCy?: cytoscape.Core }).__cybertraceCy = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
      delete (window as unknown as { __cybertraceCy?: cytoscape.Core }).__cybertraceCy;
    };
  }, [graphData, layoutName, nodeMap, edgeMap]);

  // Search highlighting in Cytoscape
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes().removeClass("highlighted");
    const term = searchQuery.trim().toLowerCase();
    if (!term) return;
    const matches = cy.nodes().filter((n) => {
      const lbl = String(n.data("label") ?? "").toLowerCase();
      return lbl.includes(term);
    });
    if (matches.length > 0) {
      matches.addClass("highlighted");
      cy.fit(matches, 60);
    }
  }, [searchQuery]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Intelligence Correlation Graph
          </h1>
          <p className="text-xs text-slate-600">
            Interactive network of complaints, shared normalized indicators, and look-alike domains.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            href="/campaigns"
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50"
          >
            View Campaigns ({campaignsQuery.data?.total ?? "—"})
          </Link>
          <Button
            type="button"
            size="sm"
            onClick={() => correlateMutation.mutate()}
            disabled={correlateMutation.isPending}
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${correlateMutation.isPending ? "animate-spin" : ""}`}
            />
            {correlateMutation.isPending ? "Correlating..." : "Recompute Correlations"}
          </Button>
        </div>
      </div>

      {/* Guardrail Disclaimer Banner */}
      <div className="flex items-start gap-2.5 rounded-lg border border-blue-200 bg-blue-50/80 px-4 py-3 text-xs text-slate-800">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
        <p>
          <strong>Investigative Lead Notice:</strong> Every link represents a{" "}
          <strong>possible relationship and requires human verification</strong>. Graph
          correlations and blacklist matches never prove guilt or target a person.
        </p>
      </div>

      {/* Filters & Layout Bar */}
      <Card>
        <CardContent className="grid grid-cols-1 gap-3 pt-4 sm:grid-cols-2 lg:grid-cols-7">
          <div className="relative lg:col-span-2">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
            <Input
              aria-label="Search node label"
              placeholder="Search node (e.g. TN-2026-001, sample@upi)..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="pl-8 text-xs"
            />
          </div>

          <select
            aria-label="Filter by campaign or infra cluster"
            value={campaignId}
            onChange={(e) => setCampaignId(e.target.value)}
            className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
          >
            <option value="">All Clusters</option>
            {(campaignsQuery.data?.items ?? []).map((c) => (
              <option key={c.id} value={String(c.id)}>
                {c.name} ({c.complaint_count} complaints)
              </option>
            ))}
            {(infraClustersQuery.data?.clusters ?? []).map((ic) => (
              <option key={ic.id} value={String(ic.id)}>
                {ic.name} ({ic.domains?.length ?? 0} domains)
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by relation type"
            value={relationTypeFilter}
            onChange={(e) => setRelationTypeFilter(e.target.value)}
            className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
          >
            <option value="">All Relation Types</option>
            <option value="shared_payment_id">Shared Payment ID</option>
            <option value="shared_domain">Shared Domain</option>
            <option value="lookalike_domain">Look-alike Domain</option>
            <option value="shared_ip">Infra: Shared IP</option>
            <option value="shared_nameserver">Infra: Shared Nameserver</option>
            <option value="shared_ssl_cert">Infra: Shared SSL Cert</option>
            <option value="shared_registrar_pattern">Infra: Registrar+Date</option>
            <option value="redirect_or_page_link">Infra: Redirect / Link</option>
          </select>

          <select
            aria-label="Filter by node type"
            value={nodeTypeFilter}
            onChange={(e) => setNodeTypeFilter(e.target.value)}
            className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
          >
            <option value="">All Node Types</option>
            {Object.entries(NODE_STYLE_CONFIG).map(([key, cfg]) => (
              <option key={key} value={key}>
                {cfg.label}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by district"
            value={districtFilter}
            onChange={(e) => setDistrictFilter(e.target.value)}
            className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
          >
            <option value="">All Districts</option>
            {(complaintsMetaQuery.data?.districts ?? []).map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>

          <div className="flex gap-2">
            <select
              aria-label="Minimum edge weight"
              value={minWeight}
              onChange={(e) => setMinWeight(e.target.value)}
              className="h-9 w-1/2 rounded-md border border-slate-300 bg-white px-2 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
            >
              <option value="0">Weight ≥ 0.0</option>
              <option value="0.6">Weight ≥ 0.60</option>
              <option value="0.8">Weight ≥ 0.80</option>
              <option value="0.9">Weight ≥ 0.90</option>
            </select>

            <select
              aria-label="Graph layout"
              value={layoutName}
              onChange={(e) => setLayoutName(e.target.value)}
              className="h-9 w-1/2 rounded-md border border-slate-300 bg-white px-2 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-600"
            >
              {LAYOUT_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </CardContent>
      </Card>

      {/* Main Canvas + Inspector Side Panel */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle className="flex items-center gap-2">
                <Network className="h-4 w-4 text-blue-700" />
                <span>Correlation Network</span>
              </CardTitle>
              <CardDescription>
                {graphData
                  ? `${graphData.total_nodes} nodes · ${graphData.total_edges} edges (click any node or edge to inspect evidence)`
                  : "Loading network..."}
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {graphQuery.isLoading ? (
              <LoadingState label="Building Cytoscape correlation graph..." />
            ) : graphQuery.isError ? (
              <ErrorState
                message={(graphQuery.error as Error).message}
                onRetry={() => graphQuery.refetch()}
              />
            ) : !graphData || graphData.nodes.length === 0 ? (
              <EmptyState
                title="No correlation edges match these filters"
                description="Run indicator extraction on complaints first, click 'Recompute Correlations', or relax your filter settings."
              />
            ) : (
              <div
                ref={cyContainerRef}
                aria-label="Correlation graph canvas"
                className="h-[520px] w-full rounded-md border border-slate-200 bg-slate-50/40"
              />
            )}

            {/* Legend */}
            <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 pt-3 text-[11px] text-slate-700">
              <span className="font-semibold text-slate-600">Legend:</span>
              {Object.entries(NODE_STYLE_CONFIG).map(([key, cfg]) => (
                <span key={key} className="inline-flex items-center gap-1.5">
                  <span
                    className="inline-block h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: cfg.color }}
                  />
                  <span>{cfg.label}</span>
                </span>
              ))}
              <span className="inline-flex items-center gap-1.5 text-orange-700">
                <span className="inline-block w-4 border-t-2 border-dashed border-orange-600" />
                <span>Look-alike</span>
              </span>
              <span className="inline-flex items-center gap-1.5 text-purple-800">
                <span className="inline-block w-4 border-t-2 border-purple-700" />
                <span>Shared IP</span>
              </span>
              <span className="inline-flex items-center gap-1.5 text-teal-800">
                <span className="inline-block w-4 border-t-2 border-teal-600" />
                <span>Shared NS</span>
              </span>
              <span className="inline-flex items-center gap-1.5 text-rose-800">
                <span className="inline-block w-4 border-t-2 border-rose-700" />
                <span>Shared SSL</span>
              </span>
              <span className="inline-flex items-center gap-1.5 text-blue-700">
                <span className="inline-block w-4 border-t-2 border-dashed border-blue-600" />
                <span>Redirect Link</span>
              </span>
            </div>
          </CardContent>
        </Card>

        {/* Side Inspector Panel */}
        <Card>
          <CardHeader>
            <CardTitle>Evidence & Link Inspector</CardTitle>
            <CardDescription>
              Select a node or edge on the graph to view reasons, status, and linked complaints.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            {!selected ? (
              <div className="rounded-md border border-dashed border-slate-200 bg-slate-50 p-6 text-center text-slate-500">
                Click any node or edge in the correlation graph to inspect supporting evidence.
              </div>
            ) : selected.kind === "node" ? (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Badge variant="outline" className="uppercase">
                    {selected.node.node_type}
                  </Badge>
                  {selected.node.status ? (
                    <StatusBadge status={selected.node.status} />
                  ) : null}
                </div>

                <div>
                  <p className="text-[11px] text-slate-500">Value</p>
                  <p className="break-all font-mono text-sm font-semibold text-slate-900">
                    {selected.node.label}
                  </p>
                </div>

                {selected.node.complaint_id ? (
                  <div className="space-y-1.5 rounded border border-slate-200 bg-slate-50 p-3">
                    <p className="font-medium text-slate-800">
                      District: {selected.node.district ?? "—"}
                    </p>
                    <Link
                      href={`/complaints/${selected.node.complaint_id}`}
                      className="inline-flex items-center gap-1 font-medium text-blue-700 hover:underline"
                    >
                      Open Complaint Detail <ExternalLink className="h-3 w-3" />
                    </Link>
                  </div>
                ) : null}

                {(selected.node.node_type === "domain" ||
                  selected.node.node_type === "url") ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="w-full"
                    disabled={scanNodeMutation.isPending}
                    onClick={() => scanNodeMutation.mutate(selected.node.label)}
                  >
                    <Globe className="h-3.5 w-3.5" />
                    {scanNodeMutation.isPending ? "Scanning..." : "Scan this site"}
                  </Button>
                ) : null}

                {selected.node.node_type === "domain" && domainStatusQuery.data ? (
                  <div className="space-y-1 rounded border border-slate-200 bg-slate-50 p-3">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-800">
                        Intel Catalog Status
                      </span>
                      <StatusBadge status={domainStatusQuery.data.status} />
                    </div>
                    <p className="text-slate-600">{domainStatusQuery.data.reason}</p>
                    <p className="text-[11px] text-slate-500">
                      Source: {domainStatusQuery.data.source} · Reliability:{" "}
                      {domainStatusQuery.data.reliability}
                    </p>
                  </div>
                ) : null}

                <div>
                  <p className="mb-1.5 font-semibold text-slate-800">
                    Why It Is Linked ({connectedEdgesForSelectedNode.length} relationships)
                  </p>
                  <p className="mb-2 text-[11px] text-amber-800">
                    Possible relationship — requires human verification.
                  </p>
                  <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                    {connectedEdgesForSelectedNode.map((edge) => {
                      const otherId =
                        edge.source === selected.node.id
                          ? edge.target
                          : edge.source;
                      const otherNode = nodeMap.get(otherId);
                      return (
                        <div
                          key={edge.id}
                          className="rounded border border-slate-200 bg-white p-2.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <Badge variant="secondary">{edge.relation_type}</Badge>
                            <span className="font-mono text-[11px] text-slate-600">
                              Conf: {Math.round(edge.confidence * 100)}%
                            </span>
                          </div>
                          <p className="mt-1 text-slate-700">{edge.reason}</p>
                          {otherNode?.complaint_id ? (
                            <Link
                              href={`/complaints/${otherNode.complaint_id}`}
                              className="mt-1 inline-flex items-center gap-1 font-mono text-[11px] font-semibold text-blue-700 hover:underline"
                            >
                              {otherNode.label} ({otherNode.district}){" "}
                              <ExternalLink className="h-3 w-3" />
                            </Link>
                          ) : otherNode ? (
                            <p className="mt-1 font-mono text-[11px] text-slate-600">
                              → {otherNode.label}
                            </p>
                          ) : null}
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            ) : (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <Badge variant="warning">{selected.edge.relation_type}</Badge>
                  <span className="font-mono font-semibold text-slate-800">
                    Confidence: {Math.round(selected.edge.confidence * 100)}%
                  </span>
                </div>

                <div className="flex items-start gap-2 rounded border border-amber-200 bg-amber-50 p-2.5 text-[11px] text-amber-900">
                  <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>
                    Possible relationship, requires verification. Weight:{" "}
                    {selected.edge.weight}
                  </span>
                </div>

                <div>
                  <p className="text-[11px] font-semibold text-slate-600">
                    Why It Is Linked
                  </p>
                  <p className="mt-0.5 text-slate-800">{selected.edge.reason}</p>
                </div>

                <div>
                  <p className="text-[11px] font-semibold text-slate-600">
                    Connected Nodes
                  </p>
                  <div className="mt-1 space-y-1 font-mono text-[11px]">
                    {[selected.edge.source, selected.edge.target].map((nid) => {
                      const n = nodeMap.get(nid);
                      if (!n) return <div key={nid}>{nid}</div>;
                      return n.complaint_id ? (
                        <div key={nid}>
                          <Link
                            href={`/complaints/${n.complaint_id}`}
                            className="text-blue-700 hover:underline"
                          >
                            {n.label} ({n.district})
                          </Link>
                        </div>
                      ) : (
                        <div key={nid} className="text-slate-800">
                          {n.node_type}: {n.label}
                        </div>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <p className="text-[11px] font-semibold text-slate-600">Evidence</p>
                  <pre className="mt-1 max-h-48 overflow-auto rounded border border-slate-200 bg-slate-50 p-2 text-[11px] text-slate-700">
                    {JSON.stringify(selected.edge.evidence, null, 2)}
                  </pre>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function CorrelationGraphPage() {
  return (
    <Suspense fallback={<LoadingState label="Loading correlation graph..." />}>
      <GraphWorkspaceInner />
    </Suspense>
  );
}
