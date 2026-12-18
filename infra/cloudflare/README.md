# Cloudflare deployment

The Next.js app can be deployed to Cloudflare Pages using the OpenNext Cloudflare adapter when supported by the selected Next.js features. Verify current adapter compatibility before production deployment.

FastAPI is a Python ASGI service and is not assumed to run directly on Cloudflare Workers. Deploy it to compatible Python compute, or redesign individual endpoints for Workers. Configure secrets through the provider dashboard, never in Git.

No deployment has been performed by this scaffold.
