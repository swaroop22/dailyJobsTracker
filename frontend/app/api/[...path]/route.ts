// Forwards /api/* to the FastAPI backend. BACKEND_URL is read on each request, so the
// same build works everywhere, and the browser never needs CORS or the backend's address.
import type { NextRequest } from 'next/server';

export const dynamic = 'force-dynamic';

async function forward(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const base = (process.env.BACKEND_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '');
  const path = (await params).path.map(encodeURIComponent).join('/');
  try {
    const response = await fetch(`${base}/api/${path}${request.nextUrl.search}`, {
      method: request.method,
      cache: 'no-store',
      signal: AbortSignal.timeout(55_000),
    });
    return new Response(response.body, {
      status: response.status,
      headers: { 'content-type': response.headers.get('content-type') ?? 'application/json' },
    });
  } catch {
    return Response.json({ detail: 'The API is not reachable. Check that the backend is running.' }, { status: 502 });
  }
}

export { forward as GET, forward as POST };
