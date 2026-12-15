# V3 model review integration patch

Apply to the root of Taskflow_SE_Workflow_Studio_V2 (same folder as p6, frontend and .env).
Stop the previous server, extract this archive into the project root and overwrite the listed files.
The archive does not include .env and will not change your API key.

Start: python -m p6 serve --port 3000 --open
Open the project input page, load the chat/community example, generate the draft, and click the real model review tab.
Press backend configuration check, then trigger one of product / architecture / PM / quality review roles.
A successful response records the actual model, elapsed milliseconds, usage when returned, request/response references,
and an explicit human decision. History and evidence can be reopened and exported. API errors remain marked FAILED.

This patch does not automatically execute generated code or claim that review is completed software.
Requirements and workflow edits are human-reviewed and must be applied to the existing editable draft.
It uses the existing AIClient and LLM_API_KEY, LLM_BASE_URL, LLM_MODEL in the project root .env or environment.
No secrets are stored in frontend or included in the patch.
Tests: 24 frontend tests, 4 new backend review tests, 2 existing datastore tests passed.
The existing HTTP test could not connect to localhost in the restricted environment.
Real provider calls have not been performed here; verify with the configured API in your local browser.


## V4 correction
The normal Start action now opens the real, human-triggered model review page, using the selected task's confirmed requirement baseline.
Legacy free-text tasks retain their input and prompt for missing acceptance criteria.
The preset timeout scenario is an explicitly labeled local demonstration only; it is not sent to the API or treated as a real failure.
Previously saved demo records are retained and explicitly labeled. Real reviews remain separate and are retrievable from the review history.
25 frontend tests and 4 studio-review backend tests passed. Actual provider connectivity requires the local configured API.
