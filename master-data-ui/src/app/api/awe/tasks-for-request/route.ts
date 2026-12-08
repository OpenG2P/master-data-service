import { NextRequest } from "next/server";
import { proxyToBackend } from "@/app/api/_lib/backend-proxy";

export async function POST(request: NextRequest) {
	return proxyToBackend({
		req: request,
		targetEndpoint: "/catalogue/awe/list_tasks_for_request",
		buildPayload: (body) => ({
			request_payload: {
				request_id: body.request_id,
			},
		}),
		transformResponse: (responseBody) => {
			const data = responseBody?.response_payload;
			const items = data?.items ?? [];
			return {
				tasks: items,
				total: data?.total ?? items.length,
			};
		},
	});
}
