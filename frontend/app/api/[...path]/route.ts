// Answers /api/*. On Vercel the data comes from the JSON files in the GitHub repository.
// Everywhere else, or when BACKEND_URL is set, requests go to the FastAPI backend.
import type { NextRequest } from 'next/server';
import { answer } from '@/lib/json-source';

export const dynamic = 'force-dynamic';
export const maxDuration = 60;

const useJson = () => !process.env.BACKEND_URL && Boolean(process.env.VERCEL || process.env.DATA_URL);

async function handle(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const path = (await params).path.map(encodeURIComponent).join('/');
  if (useJson()) return answer(request.method, path, request.nextUrl.searchParams);

  const base = (process.env.BACKEND_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '');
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

export { handle as GET, handle as POST };
