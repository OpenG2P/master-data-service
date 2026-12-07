import type { ApprovalTask } from "../types/approval";

/** Lowest open/claimed stage_order, else 1 (for submit_task_decision current_stage). */
export function currentStageFromTasks(tasks: ApprovalTask[]): number {
	const open = tasks
		.filter((t) => {
			const s = (t.status || "").toLowerCase();
			return s === "open" || s === "claimed";
		})
		.map((t) => t.stage_order)
		.filter((n) => typeof n === "number" && n >= 1);
	if (open.length === 0) return 1;
	return Math.min(...open);
}
