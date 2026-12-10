"""Built frontend delivery and registration contract.

The executable ``BuiltFrontendStaticRouter`` is implemented in UD-24. This
module documents its required behavior and does not define or export a second
router component.

Built-serving HTTP interface
----------------------------

* ``GET /`` serves the built frontend entry page as text.
* ``GET /assets/{asset_path:path}`` serves the requested built asset as bytes.
* ``GET /self-play`` serves the built frontend entry page for the self-play SPA
  route.

The router also provides SPA fallback delivery for eligible frontend paths,
including ``/self-play``. Do not intercept ``/api``, ``/ws``, ``/metrics``,
``/health``, or ``/assets`` with the SPA fallback. The explicit asset route
handles built assets.

Registration surface
--------------------

In ``make start`` mode, ``BackendRuntimeRegistrationHost`` registers
``BuiltFrontendStaticRouter`` and the built ``frontend/dist`` artifacts.
Register backend routes before static delivery so frontend handling cannot
shadow backend routes.

Missing built artifacts or missing static-route registration prevents the
declared built frontend behavior. Verify delivery of the root page and assets,
SPA navigation to ``/self-play``, and that backend routes are not shadowed.
"""