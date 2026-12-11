# CineMatch

A public-facing, non-commercial academic movie discovery application. The optimized hybrid recommendation pipeline is the only mode exposed in the interface. It combines lexical and multilingual semantic retrieval, structured movie metadata and reference-movie similarity. English and Romanian queries are supported with limitations.

## Run locally

Use the separate `prepare_public_data.py` helper distributed with the release to copy the original catalog, enriched metadata and matching precomputed embeddings into `data/`. The public release deliberately does not fall back to the tiny starter catalog. Use Python 3.11 (or the same version as your existing working environment). Install `requirements.txt` if using a new environment.

Copy `.streamlit/secrets.example.toml` to `.streamlit/secrets.toml`. For local-only testing use `PUBLIC_DEPLOYMENT = "false"`, set `TMDB_READ_TOKEN`, and omit both Supabase settings and catalog bucket settings. Local ratings use a new SQLite database. To avoid mixing test and real feedback, use a separate Supabase project for staging or test locally with SQLite before configuring your production database.

Run `python -m streamlit run app.py` from this folder. The first request may download the multilingual E5 model. The precomputed catalog embeddings are reused; the engine is cached for the running server. Check available host memory and actual cold startup.

## Public hosting

1. Review the [TMDB API terms](https://www.themoviedb.org/api-terms-of-use) and [attribution requirements](https://www.themoviedb.org/about/logos-attribution), including permitted caching and storage of derived data. Obtain any needed permission before uploading cached metadata/embeddings to a host. Do not redistribute a raw dataset in a public GitHub repository. Place an approved TMDB logo at `assets/tmdb_logo.png` before launching. The app already includes the required textual notice and JustWatch credit.
2. Create a Supabase project. In SQL Editor, run `supabase.sql` once. The SQL creates new release-only tables and RPC functions. Existing `cinematch_events` data is not deleted or imported. Raw tables and RPCs are restricted to the backend service role. No browser receives your secret key.
3. In Supabase Storage create a **private** bucket named `cinematch-data`. Upload the `catalog_bundle.zip` produced by the helper, if this use is permitted by your TMDB terms. Do not upload secrets, code, personal data or SQLite files. Check the bucket's file-size limit. The app fetches the private bundle on a fresh instance with server credentials. If you already have persistent permitted data files on your server, you can omit the bucket settings.
4. Create a new GitHub repository containing **only the contents of `CineMatch_public`**. Do not upload the parent folder, helper output, original research folder, local data or feedback database. The `.gitignore` excludes local data and secrets. Verify `git status` before committing.
5. Deploy via [Streamlit Community Cloud](https://share.streamlit.io/), with entrypoint `app.py` and Python 3.11 (or your working Python version). In advanced settings add the values in `.streamlit/secrets.example.toml`, using real credentials. `SUPABASE_KEY` is a server-only `sb_secret_...` key (or a legacy service_role JWT); never use a publishable/anon key. Set `PUBLIC_DEPLOYMENT = "true"`. Configure the app as public. If a cloud feedback connection fails, the app does not silently write ratings to temporary local SQLite.
6. Verify deployment from a separate browser/device: recommendations, posters, trailers, streaming, feedback opt-in, rating persistence, browser identity retention, statistics and actual resource usage. Do not publish sample or generated votes. A new production database starts at zero; keep any pre-launch tests in a staging database or report them separately. If the host exceeds memory, use a host with sufficient RAM; do not silently substitute a different model.

## What the public counters mean

- **Unique visitors:** consenting browser profiles registered at least once, even if they only open the statistics or About page.
- **Unique users with recommendations:** distinct consenting profiles with at least one successful nonempty recommendation request. Use this as the most meaningful unique usage measure.
- **Sessions:** independent Streamlit sessions, not unique people. Reruns in a session are deduplicated.
- **Recommendation requests:** successful nonempty logged recommendation sets, not number of returned movies.
- **Overall app rating:** one editable 1–5 star vote per consenting profile that has used recommendations. The mean is weighted equally by profile. Ratings are restored when the same browser returns.
- **Recommendation rating:** one editable vote per saved recommendation set; repeat updates do not create extra votes. The dashboard also counts distinct recommendation raters.

The browser stores a random UUID only after explicit opt-in. The server stores its SHA-256 hash and timestamps, session/request IDs and optional ratings. No account is required. Queries, IPs, names and email addresses are not stored in the feedback database. Hosting infrastructure can have separate logs. Local storage can be blocked; such visitors can still use the app but will not be counted. Refreshing or reopening the same browser normally preserves identity. Clearing storage, using private browsing, different devices, or opting out and back in can create new IDs; shared browsers count once. This is not authenticated unique-human tracking or fraud-proof voting. Opting out deletes the local identifier and stops future collection, but retains past records. The project owner should establish and communicate a suitable data retention/deletion policy and review local privacy requirements before launch.

## Maintenance

To update catalog data, rebuild/enrich and generate matching embeddings in the original research project. Re-run the separate packaging helper and replace the private storage bundle, then restart/redeploy a fresh instance (remove old local cached assets on a persistent host). The bundled files must always come from the same catalog snapshot. Streaming availability filters use the downloaded snapshot and live cards check offers when possible. Content exclusions are best-effort, not guarantees.

Do not change the ranking logic during public collection without documenting the change. Keep the full research project and benchmark results separately for your presentation.
