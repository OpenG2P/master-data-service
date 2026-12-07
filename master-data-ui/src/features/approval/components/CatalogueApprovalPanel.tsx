"use client";

import { useCallback, useMemo, useState } from "react";
import { useTranslations } from "next-intl";
import Button from "@/components/Button";
import { useApprovalTasks, useSubmitApprovalDecision } from "../hooks";
import { currentStageFromTasks } from "../utils/currentStage";
import ApprovalDecisionDialog from "./ApprovalDecisionDialog";

interface Props {
	requestId: string;
	artifactType: string;
	artifactId: string;
	publishPermission: string;
	/** Draft still awaiting AWE terminal decision. */
	isPending: boolean;
	/** Quieter label for published / historical versions. */
	history?: boolean;
	onChanged: () => void;
}

/**
 * Compact Approvals button. Opens a popup for stage info and (when pending)
 * approve/reject.
 */
export default function CatalogueApprovalPanel({
	requestId,
	artifactType,
	artifactId,
	publishPermission,
	isPending,
	history = false,
	onChanged,
}: Props) {
	const t = useTranslations();
	const [open, setOpen] = useState(false);
	const { tasks, loadingTasks, refetchTasks, error } = useApprovalTasks(requestId);

	const sortedTasks = useMemo(
		() => [...tasks].sort((a, b) => (a.stage_order ?? 0) - (b.stage_order ?? 0)),
		[tasks],
	);

	const openCount = useMemo(
		() =>
			sortedTasks.filter((task) => {
				const s = (task.status || "").toLowerCase();
				return s === "open" || s === "claimed";
			}).length,
		[sortedTasks],
	);

	const artifactContext = useMemo(
		() => ({
			artifactId,
			artifactType,
			currentStage: currentStageFromTasks(tasks),
		}),
		[artifactId, artifactType, tasks],
	);

	const refresh = useCallback(async () => {
		await refetchTasks();
		onChanged();
	}, [refetchTasks, onChanged]);

	const { submitDecision } = useSubmitApprovalDecision(artifactContext, refresh);

	const label = history
		? t("cat_approvals_history")
		: loadingTasks && sortedTasks.length === 0
			? t("cat_approvals")
			: openCount > 0
				? t("cat_approvals_open_count", { count: openCount })
				: t("cat_approvals_count", { count: sortedTasks.length });

	return (
		<>
			<Button variant="secondary" onClick={() => setOpen(true)}>
				{label}
			</Button>
			{open ? (
				<ApprovalDecisionDialog
					open
					tasks={sortedTasks}
					isPending={isPending}
					publishPermission={publishPermission}
					loading={loadingTasks && sortedTasks.length === 0}
					error={error}
					onSubmit={submitDecision}
					onClose={() => setOpen(false)}
				/>
			) : null}
		</>
	);
}
