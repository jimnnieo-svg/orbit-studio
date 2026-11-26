import { env } from 'cloudflare:workers';
import { handle } from '../../../lib/service';
export const dynamic = 'force-dynamic';
export const GET = (request:Request) => handle(request,env,import.meta.env.DEV);
export const POST = GET;
export const PUT = GET;
