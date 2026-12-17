import ComplaintDetailClient from "./complaint-detail-client";

export function generateStaticParams() {
  return Array.from({ length: 200 }, (_, i) => ({ id: String(i + 1) }));
}

export default function ComplaintDetailPage() {
  return <ComplaintDetailClient />;
}
