const {
  test, expect, USERS, WORKSPACES, login,
} = require('./fixtures');

const MODEL = 'gemini-4-hydrogen';
const ALT_MODEL = 'gemini-3.1-flash-lite';

function providerState({ canManage = true, status = 'configured_unverified' } = {}) {
  return {
    encryption: {
      configured: true,
      active_key_version: 1,
      available_key_versions: [1],
      message: 'Workspace credentials are encrypted with authenticated encryption.',
    },
    notice: 'Mock provider state for the Phase 3B browser test. No external provider is called.',
    spending_policy: {
      monthly_spending_limit_usd: null,
      currency: 'USD',
      limit_configured: false,
      enforced: false,
      notice: 'Spending limits are stored for Phase 3F.',
    },
    providers: [
      {
        provider_key: 'gemini',
        display_name: 'Google Gemini',
        description: 'Google Gemini through the Interactions API. Cloud-hosted only.',
        configured: true,
        enabled: true,
        status,
        credential_updated_at: new Date().toISOString(),
        credential_format_hint: 'Paste a Google AI Studio / Gemini API key.',
        allowed_models: [MODEL, ALT_MODEL],
        available_models: [
          {
            model_id: MODEL,
            display_name: 'Gemini 4 Hydrogen',
            description: 'Stable general-purpose Gemini 4 model.',
            is_preview: false,
            supports_text_generation: true,
            supports_streaming: true,
            supports_tools: true,
            supports_json_schema: true,
            supports_structured_output: true,
            supports_function_calling: true,
            supports_vision: true,
            max_context_tokens: 1048576,
            max_output_tokens: 65536,
          },
          {
            model_id: ALT_MODEL,
            display_name: 'Gemini 3.1 Flash-Lite',
            description: 'Stable low-latency model.',
            is_preview: false,
            supports_text_generation: true,
            supports_streaming: true,
            supports_tools: true,
            supports_json_schema: true,
            supports_structured_output: true,
            supports_function_calling: true,
            supports_vision: true,
            max_context_tokens: 1048576,
            max_output_tokens: 65536,
          },
        ],
        can_manage: canManage,
        can_use: true,
        recommended_default_model: MODEL,
        verification_available: true,
        generation_available: true,
        verification_status: status === 'connected' ? 'connected' : 'unverified',
        verification_checked_at: status === 'connected' ? new Date().toISOString() : null,
        verification_model: status === 'connected' ? MODEL : null,
        verification_request_id: status === 'connected' ? 'browser-verify-1' : null,
        verification_error_code: null,
        verification_error_message: null,
        verification_note: 'Verification performs one minimal Gemini generation request. It may consume a small amount of API quota. No CRM data is sent.',
      },
      {
        provider_key: 'openai',
        display_name: 'OpenAI',
        description: 'OpenAI through the Responses API. Cloud-hosted only.',
        configured: false,
        enabled: false,
        status: 'not_configured',
        credential_updated_at: null,
        credential_format_hint: 'Paste an OpenAI API key.',
        allowed_models: [],
        available_models: [
          {
            model_id: 'gpt-6.2-sol',
            display_name: 'GPT-6.2 Sol',
            description: 'Stable general-purpose model.',
            is_preview: false,
            supports_text_generation: true,
            supports_streaming: true,
            supports_tools: true,
            supports_json_schema: true,
            supports_structured_output: true,
            supports_function_calling: true,
            supports_reasoning: true,
            supports_vision: true,
            max_context_tokens: 1050000,
            max_output_tokens: 128000,
          },
        ],
        can_manage: canManage,
        can_use: true,
        recommended_default_model: 'gpt-6.2-sol',
        verification_available: true,
        generation_available: true,
        verification_status: 'not_configured',
        verification_checked_at: null,
        verification_model: null,
        verification_request_id: null,
        verification_error_code: null,
        verification_error_message: null,
        verification_note: 'Verification performs one minimal OpenAI Responses request. store=false does not guarantee zero retention.',
      },
      {
        provider_key: 'anthropic',
        display_name: 'Anthropic Claude',
        description: 'Anthropic Claude through the Claude API. Cloud-hosted only.',
        configured: false,
        enabled: false,
        status: 'not_configured',
        credential_updated_at: null,
        credential_format_hint: 'Paste an Anthropic API key.',
        allowed_models: [],
        available_models: [],
        can_manage: canManage,
        can_use: true,
        recommended_default_model: null,
        verification_available: false,
        generation_available: false,
        verification_status: 'unavailable',
        verification_checked_at: null,
        verification_model: null,
        verification_request_id: null,
        verification_error_code: null,
        verification_error_message: null,
        verification_note: 'Connection verification is unavailable until the corresponding provider adapter is implemented.',
      },
    ],
  };
}

async function mockProviderState(page, state) {
  await page.route('**/api/ai/providers', async (route) => {
    if (route.request().method() !== 'GET') {
      await route.continue();
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(state),
    });
  });
}

async function installFakeNovaTransport(page) {
  await page.evaluate(() => {
    const originalFetch = window.fetch.bind(window);
    window.__novaFetchPayloads = [];
    window.__novaAborted = false;
    window.__novaStreamMode = 'success';
    window.fetch = async (url, options = {}) => {
      const target = String(url);
      if (target.includes('/api/ai/chat/stream')) {
        const payload = options.body ? JSON.parse(options.body) : null;
        window.__novaFetchPayloads.push({ url: target, payload });
        if (window.__novaStreamMode === 'error') {
          return new Response(
            JSON.stringify({
              detail: {
                code: 'provider_rate_limited',
                message: 'Gemini rate limit reached. Wait before retrying.',
              },
            }),
            { status: 429, headers: { 'Content-Type': 'application/json' } },
          );
        }
        const encoder = new TextEncoder();
        const send = (controller, type, data) => {
          controller.enqueue(
            encoder.encode(`event: ${type}\ndata: ${JSON.stringify({ type, ...data })}\n\n`),
          );
        };
        const stream = new ReadableStream({
          start(controller) {
            send(controller, 'start', { request_id: 'browser-stream-1' });
            send(controller, 'delta', { delta: 'Hello ' });
            if (window.__novaStreamMode === 'slow') {
              send(controller, 'delta', { delta: 'partial' });
              const onAbort = () => {
                window.__novaAborted = true;
                try {
                  controller.error(new DOMException('Aborted', 'AbortError'));
                } catch (error) {
                  // Stream may already be closed.
                }
              };
              if (options.signal) {
                options.signal.addEventListener('abort', onAbort, { once: true });
              }
              return;
            }
            setTimeout(() => send(controller, 'delta', { delta: 'Gemini' }), 30);
            setTimeout(() => {
              send(controller, 'usage', {
                usage: { input_tokens: 5, output_tokens: 2, total_tokens: 7 },
                request_id: 'browser-stream-1',
              });
              send(controller, 'done', {
                request_id: 'browser-stream-1',
                usage_recorded: true,
              });
              controller.close();
            }, 70);
          },
        });
        return new Response(stream, {
          status: 200,
          headers: { 'Content-Type': 'text/event-stream' },
        });
      }
      if (target.endsWith('/api/ai/chat')) {
        const payload = options.body ? JSON.parse(options.body) : null;
        window.__novaFetchPayloads.push({ url: target, payload });
        return new Response(
          JSON.stringify({
            status: 'success',
            context_page: 'mission_control',
            response_title: 'Template draft',
            content: 'Template mode response',
            suggested_actions: [],
            mode: 'template',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return originalFetch(url, options);
    };
  });
}

test.describe('Phase 3B Gemini and Nova integration', () => {
  test('owner verifies Gemini and sees connected state without a stored-key shortcut', async ({ page }) => {
    const state = providerState();
    await mockProviderState(page, state);
    await page.route('**/api/ai/providers/gemini/verify*', async (route) => {
      state.providers[0].status = 'connected';
      state.providers[0].verification_status = 'connected';
      state.providers[0].verification_checked_at = new Date().toISOString();
      state.providers[0].verification_model = MODEL;
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          provider_key: 'gemini',
          model_id: MODEL,
          status: 'connected',
          verified: true,
          request_id: 'browser-verify-1',
          usage: { input_tokens: 4, output_tokens: 1, total_tokens: 5 },
          checked_at: new Date().toISOString(),
          usage_recorded: true,
          message: 'Gemini responded successfully to a minimal verification request. It may have consumed a small amount of API quota.',
        }),
      });
    });

    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#settings');
    await page.waitForSelector('.settings-cards-grid');
    await page.locator('.settings-card', { hasText: 'AI Providers' }).click();
    const body = page.locator('#ai-providers-body');
    await expect(body).toContainText('Google Gemini');
    await expect(body).toContainText('Configured · unverified');
    await expect(body).toContainText('Verification performs one minimal Gemini generation request');
    await expect(page.locator('#ai-verify-model-gemini')).toHaveValue(MODEL);
    await page
      .locator('.card', { has: page.locator('#ai-verify-model-gemini') })
      .getByRole('button', { name: 'Verify connection' })
      .click();
    await expect(page.locator('.toast', { hasText: 'Gemini responded successfully' }).last()).toBeVisible();
    await expect(body).toContainText('Connected');
  });

  test('Gemini streams, switches approved models, cancels and exposes provider errors', async ({ page }) => {
    const state = providerState({ status: 'connected' });
    await mockProviderState(page, state);
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#relationships');
    await page.waitForSelector('.detail-workspace-panel');
    await page.waitForSelector('#nova-mode-select');
    await page.waitForFunction(() => {
      const option = document.getElementById('nova-mode-gemini-option');
      return option && !option.disabled;
    });
    await installFakeNovaTransport(page);

    await page.selectOption('#nova-mode-select', 'gemini');
    await page.fill('#nova-source-text', 'Synthetic source text for a VFX producer.');
    await page.fill('#nova-chat-input', 'Write a short follow-up.');
    await page.click('#nova-send-btn');
    await expect(page.locator('.copilot-response-body')).toContainText('Hello Gemini');
    let payload = await page.evaluate(() => window.__novaFetchPayloads.at(-1).payload);
    expect(payload.mode).toBe('provider');
    expect(payload.provider).toBe('gemini');
    expect(payload.model).toBe(MODEL);
    expect(payload.source_text).toContain('Synthetic source text');
    expect(payload.entity_id).toBeUndefined();

    await page.selectOption('#nova-model-select', ALT_MODEL);
    await page.fill('#nova-chat-input', 'Try the alternate approved model.');
    await page.click('#nova-send-btn');
    await expect(page.locator('.copilot-response-body')).toContainText('Hello Gemini');
    payload = await page.evaluate(() => window.__novaFetchPayloads.at(-1).payload);
    expect(payload.model).toBe(ALT_MODEL);

    await page.evaluate(() => {
      window.__novaStreamMode = 'slow';
    });
    await page.fill('#nova-chat-input', 'Stream slowly.');
    await page.click('#nova-send-btn');
    await expect(page.locator('.copilot-response-body')).toContainText('Hello partial');
    await page.getByRole('button', { name: 'Cancel' }).click();
    await expect.poll(() => page.evaluate(() => window.__novaAborted)).toBe(true);
    await expect(page.locator('.copilot-response-body')).toContainText('[Generation cancelled]');

    await page.evaluate(() => {
      window.__novaStreamMode = 'error';
    });
    await page.fill('#nova-chat-input', 'Trigger a provider error.');
    await page.click('#nova-send-btn');
    await expect(page.locator('#nova-stream-error')).toContainText('Gemini rate limit reached');
  });

  test('template mode remains explicit and viewer restrictions are visible', async ({ page }) => {
    const state = providerState({ status: 'connected' });
    await mockProviderState(page, state);
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#mission-control');
    await page.waitForSelector('#nova-mode-select');
    await installFakeNovaTransport(page);
    await page.selectOption('#nova-mode-select', 'template');
    await page.fill('#nova-chat-input', 'Use template mode.');
    await page.click('#nova-send-btn');
    await expect(page.locator('.copilot-response-body')).toContainText('Template mode response');
    const payload = await page.evaluate(() => window.__novaFetchPayloads.at(-1).payload);
    expect(payload.mode).toBe('template');
    expect(payload.provider).toBeUndefined();
    expect(payload.source_text).toBeUndefined();

    const memberContext = await page.context().browser().newContext();
    const memberPage = await memberContext.newPage();
    await mockProviderState(memberPage, providerState({ canManage: false, status: 'connected' }));
    await login(memberPage, USERS.member.email, { choose: WORKSPACES.alpha });
    await memberPage.goto('/#relationships');
    await memberPage.waitForSelector('.detail-workspace-panel');
    await memberPage.waitForSelector('#nova-mode-select');
    await memberPage.waitForFunction(() => {
      const option = document.getElementById('nova-mode-gemini-option');
      return option && !option.disabled;
    });
    await memberPage.selectOption('#nova-mode-select', 'gemini');
    await expect(memberPage.locator('#nova-model-select')).toHaveValue(MODEL);
    await memberContext.close();

    const viewerContext = await page.context().browser().newContext();
    const viewerPage = await viewerContext.newPage();
    await login(viewerPage, USERS.viewer.email, { choose: WORKSPACES.alpha });
    await viewerPage.goto('/#mission-control');
    await viewerPage.waitForSelector('#nova-chat-input');
    await expect(viewerPage.locator('#nova-chat-input')).toBeDisabled();
    await expect(viewerPage.locator('#copilot-stream')).toContainText('Read-only access');
    await viewerContext.close();
  });
});
