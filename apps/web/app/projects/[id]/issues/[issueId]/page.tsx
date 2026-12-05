import { IssueWorkspace } from "@/components/issue-workspace";

export default async function IssuePage({
  params,
}: {
  params: Promise<{ id: string; issueId: string }>;
}) {
  const { id, issueId } = await params;
  return <IssueWorkspace projectId={id} issueId={issueId} />;
}
