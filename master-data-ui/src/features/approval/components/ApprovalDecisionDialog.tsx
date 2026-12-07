"use client";

import { useMemo, useState } from "react";
import { useTranslations } from "next-intl";
import Button from "@/components/Button";
import { useAuth } from "@/context/Authcontext";
import { useRbac } from "@/context/RbacContext";
import { ErrorBox, Modal, formatDateTime, textareaClass } from "@/features/catalogue/components/ui";
import type { ApprovalTask } from "../types/approval";

const MESSAGE_MAX_LENGTH = 100;

const statusClassMap: Record<string, string> = {
	open: "text-amber-700",
	claimed: "text-amber-700",
	completed: "text-green-700",
	cancelled: "text-red-600",
};

interface Props {
	open: boolean;
	tasks: ApprovalTask[];
	isPending: boolean;
	publishPermission: string;
	loading?: boolean;
	error?: string | null;
	onSubmit: (taskId: string, action: "approve" | "reject", comment: string) => Promise<boolean>;
	onClose: () => void;
}

function useIdentityIds() {
	const { user } = useAuth();
	return useMemo(() => {
		const u = (user ?? {}) as Record<string, unknown>;
		return new Set(
			[u.preferred_username, u.sub, u.name, u.email, u.user_name, u.username]
				.filter((v): v is string => typeof v === "string" && v.trim() !== "")
				.map((v) => v.trim().toLowerCase()),
		);
	}, [user]);
}

export default function ApprovalDecisionDialog({
	open,
	tasks,
	isPending,
	publishPermission,
	loading,
	error,
	onSubmit,
	onClose,
}: Props) {
	const t = useTranslations();
	const { user } = useAuth();
	const { can } = useRbac();
	const canAct = can(publishPermission);
	const identityIds = useIdentityIds();

	const sorted = useMemo(
		() => [...tasks].sort((a, b) => (a.stage_order ?? 0) - (b.stage_order ?? 0)),
		[tasks],
	);

	const defaultTaskId = useMemo(() => {
		const actionable = sorted.find((task) => {
			const status = (task.status || "").toLowerCase();
			const mine = identityIds.has((task.assignee || "").trim().toLowerCase());
			return mine && (status === "open" || status === "claimed");
		});
		return actionable?.id ?? sorted[0]?.id ?? null;
	}, [sorted, identityIds]);

	const [selectedId, setSelectedId] = useState<string | null>(null);
	const activeId = selectedId && sorted.some((t) => t.id === selectedId) ? selectedId : defaultTaskId;
	const task = sorted.find((t) => t.id === activeId) ?? null;

	const [comment, setComment] = useState("");
	const [submittingAction, setSubmittingAction] = useState<"approve" | "reject" | null>(null);

	const isCurrentUser = Boolean(
		task && identityIds.has((task.assignee || "").trim().toLowerCase()),
	);
	const isTaskActionable =
		Boolean(task) &&
		((task!.status || "").toLowerCase() === "open" ||
			(task!.status || "").toLowerCase() === "claimed");
	const showActions = Boolean(isPending && canAct && isCurrentUser && isTaskActionable);
	const busy = submittingAction !== null;

	const assigneeDisplay = task
		? isCurrentUser
			? ((user as { name?: string } | null)?.name || task.assignee_name || task.assignee)
			: task.assignee_name?.trim() || task.assignee
		: "";

	const handleAction = async (action: "approve" | "reject") => {
		if (!task) return;
		setSubmittingAction(action);
		const ok = await onSubmit(task.id, action, comment);
		if (ok) {
			setComment("");
			onClose();
		}
		setSubmittingAction(null);
	};

	return (
		<Modal
			open={open}
			title={t("cat_approvals")}
			onClose={busy ? () => undefined : onClose}
			maxWidth={440}
			zIndex="z-70"
			compact
		>
			{error ? <ErrorBox message={error} /> : null}
			{loading ? (
				<p className="text-[14px] text-gray-500">{t("loading")}</p>
			) : sorted.length === 0 ? (
				<p className="text-[14px] text-gray-500">{t("cat_no_approval_tasks")}</p>
			) : (
				<div className="space-y-3">
					<div className="overflow-x-auto">
						<div className="flex w-max flex-nowrap gap-1.5">
							{sorted.map((item) => {
								const active = item.id === activeId;
								return (
									<button
										key={item.id}
										type="button"
										onClick={() => {
											setSelectedId(item.id);
											setComment("");
										}}
										className={`shrink-0 rounded-lg border px-3 py-1.5 text-[14px] font-semibold transition-colors ${
											active
												? "border-[#EABB13] bg-amber-50 text-black"
												: "border-gray-200 bg-gray-50 text-gray-700 hover:border-gray-300"
										}`}
									>
										{t("cat_approval_stage")} {item.stage_order}
									</button>
								);
							})}
						</div>
					</div>

					{task ? (
						<div className="space-y-2.5 rounded-lg border border-gray-200 bg-white p-3">
							<div className="grid grid-cols-2 gap-x-3 gap-y-2.5">
								<div>
									<div className="text-[11px] font-semibold uppercase tracking-wide text-gray-500">
										{t("cat_approval_status")}
									</div>
									<div
										className={`text-[15px] font-semibold capitalize ${
											statusClassMap[task.status.toLowerCase()] ?? "text-gray-700"
										}`}
									>
										{task.status}
									</div>
								</div>
								{task.decision_action ? (
									<div>
										<div className="text-[11px] font-semibold uppercase tracking-wide text-gray-500">
											{t("cat_approval_action")}
										</div>
										<div
											className={`text-[15px] font-semibold ${
												task.decision_action === "approve"
													? "text-green-700"
													: "text-red-600"
											}`}
										>
											{task.decision_action === "approve"
												? t("cat_approval_approve")
												: t("cat_approval_reject")}
										</div>
									</div>
								) : (
									<div />
								)}
								<div className="col-span-2">
									<div className="text-[11px] font-semibold uppercase tracking-wide text-gray-500">
										{t("cat_approval_assignee")}
									</div>
									<div className="text-[14px] font-semibold text-black">{assigneeDisplay}</div>
									<div className="text-[12px] text-gray-500">
										{formatDateTime(task.completed_at || task.created_at)}
									</div>
								</div>
								{task.decision_comment ? (
									<div className="col-span-2">
										<div className="text-[11px] font-semibold uppercase tracking-wide text-gray-500">
											{t("cat_approval_message")}
										</div>
										<div className="whitespace-pre-wrap break-words text-[14px] font-medium text-black">
											{task.decision_comment}
										</div>
									</div>
								) : null}
							</div>

							{showActions ? (
								<div className="space-y-1.5 border-t border-gray-100 pt-2.5">
									<label
										className="block text-[11px] font-semibold uppercase tracking-wide text-gray-500"
										htmlFor={`awe-decide-${task.id}`}
									>
										{t("cat_approval_message")}
									</label>
									<textarea
										id={`awe-decide-${task.id}`}
										value={comment}
										onChange={(e) =>
											setComment(e.target.value.slice(0, MESSAGE_MAX_LENGTH))
										}
										maxLength={MESSAGE_MAX_LENGTH}
										rows={2}
										placeholder={t("cat_approval_message_placeholder")}
										disabled={busy}
										className={`${textareaClass} py-1.5`}
									/>
									<div className="flex flex-wrap items-center justify-between gap-2">
										<span className="text-[12px] text-gray-400">
											{comment.length}/{MESSAGE_MAX_LENGTH}
										</span>
										<div className="flex flex-wrap gap-2">
											<Button
												variant="secondary"
												disabled={busy}
												loading={submittingAction === "reject"}
												onClick={() => void handleAction("reject")}
											>
												{t("cat_approval_reject")}
											</Button>
											<Button
												variant="primary"
												disabled={busy}
												loading={submittingAction === "approve"}
												onClick={() => void handleAction("approve")}
											>
												{t("cat_approval_approve")}
											</Button>
										</div>
									</div>
								</div>
							) : null}
						</div>
					) : null}
				</div>
			)}
		</Modal>
	);
}
