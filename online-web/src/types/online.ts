export interface User { id: number; displayName: string; email: string; role: string }
export interface NodeConfig {
  key: string; parentKey: string | null; prerequisiteKeys: string[]; entry: string; title: string
  task: string; concept: string; file: string; ruleId: string; publicInputs: unknown[][]
}
export interface Template {
  manifest: { id: string; version: number; language: string; environment: string
    parameters: Record<string, unknown>; nodes: NodeConfig[] }
  files: Record<string,string>
}
export interface LabNode extends NodeConfig { status: string; scope: string[]; blockedBy?: string[]; affectedBy?: string[]; validatedVersion?: number | null }
export interface Project {
  projectId: number; publicationId: number; version: number; title: string; requirements: string
  status: string; completed: boolean; deadline: string; files: Record<string,string>; nodes: LabNode[]
  activeJobId?: number | null; submitLocked?: boolean
  retryJobId?: number | null
  recheck?: { affectedKeys: string[]; canStart: boolean; action?: string | null }
}
export interface Receipt { jobId: number; status: string; snapshotId?: number; version?: number; kind?: string; targetKeys?: string[]; affectedKeys?: string[] }
export interface Job {
  id: number; nodeKey: string; status: string; snapshotId?: number; kind?: string; version?: number
  sourceJobId?: number; targetKeys?: string[]; canRetry?: boolean
  nodeResults?: Array<{ nodeKey: string; status: string; executed: boolean; blockedBy?: string[]; summary?: Record<string,unknown> }>
  result?: { passed?: boolean; passedCount?: number; total?: number; elapsedMs?: number; peakBytes?: number
    error?: string; missingPrerequisites?: string[]; cases?: Array<{ nodeKey: string; passed: boolean
      input?: unknown[]; expected?: unknown; actual?: unknown; error?: string }> }
}
export interface Publication { id: number; title: string; status: string; deadline: string; class_name: string }
export interface Classroom { id: number; course_id: number; name: string }
export interface Draft { classId: number; title: string; requirements: string; deadline: string
  experimentId: number | null; nodeMapping?: Record<string,string>; template: Template }

