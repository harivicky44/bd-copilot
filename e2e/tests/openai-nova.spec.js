const {
  test, expect, USERS, WORKSPACES, login,
} = require('./fixtures');

const OPENAI_MODEL = 'gpt-6.2-sol';
const OPENAI_ALT = 'gpt-6.2-astra';

function modelDescriptor(modelId, displayName, description) {
  return {
    model_id: modelId,
    display_name: displayName,
    description,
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
  };
}

function providerState({
  canManage = true,
  openAIConfigured = true,
  openAIEnabled = true,
  openAIStatus = 'connected',
  allowedModels = [OPENAI_MODEL, OPENAI_ALT],
} = {}) {
  return {
    encryption: {
      configured: true,
      active_key_version: 1,
      available_key_versions: [1],
      message: 'Workspace credentials are encrypted with authenticated encryption.',
    },
    notice: 'Mock OpenAI provider state for the Phase 3C browser test. There is no automatic provider fallback.',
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
        configured: false,
        enabled: false,
        status: 'not_configured',
        credential_updated_at: null,
        credential_format_hint: 'Paste a Google AI Studio / Gemini API key.',
        allowed_models: [],
        available_models: [],
        can_manage: canManage,
        can_use: true,
        recommended_default_model: 'gemini-4-hydrogen',
        verification_available: true,
        generation_available: true,
        verification_status: 'not_configured',
        verification_checked_at: null,
        verification_model: null,
        verification_request_id: null,
        verification_error_code: null,
        verification_error_message: null,
        verification_note: 'Verification performs one minimal Gemini generation request. No CRM data is sent.',
      },
      {
        provider_key: 'openai',
        display_name: 'OpenAI',
        description: 'OpenAI through the Responses API. Cloud-hosted only.',
        configured: openAIConfigured,
        enabled: openAIConfigured && openAIEnabled,
        status: openAIConfigured ? openAIStatus : 'not_configured',
        credential_updated_at: openAIConfigured ? new Date().toISOString() : null,
        credential_format_hint: 'Paste an OpenAI API key.',
        allowed_models: openAIConfigured ? allowedModels : [],
        available_models: [
          modelDescriptor(OPENAI_MODEL, 'GPT-6.2 Sol', 'Stable general-purpose model.'),
          modelDescriptor(OPENAI_ALT, 'GPT-6.2 Astra', 'Stable flagship reasoning model.'),
        ],
        can_manage: canManage,
        can_use: true,
        recommended_default_model: OPENAI_MODEL,
        verification_available: true,
        generation_available: true,
        verification_status: openAIStatus === 'connected' ? 'connected' : 'unverified',
        verification_checked_at: openAIStatus === 'connected' ? new Date().toISOString() : null,
        verification_model: openAIStatus === 'connected' ? OPENAI_MODEL : null,
        verification_request_id: openAIStatus === 'connected' ? 'openai-verify-1' : null,
        verification_error_code: null,
        verification_error_message: null,
        verification_note: 'Verification performs one minimal OpenAI Responses request. store=false avoids application-state storage but does not guarantee zero retention; abuse-monitoring logs may be retained for up to 30 days. No CRM data is sent.',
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

async function mockOpenAIProviderState(page, state) {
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

  await page.route('**/api/ai/providers/openai', async (route) => {
    if (route.request().method() !== 'PUT') {
      await route.continue();
      return;
    }
    const payload = route.request().postDataJSON();
    const provider = state.providers.find((item) => item.provider_key === 'openai');
    if (payload.api_key) provider.configured = true;
    if (payload.allowed_models) provider.allowed_models = payload.allowed_models;
    if (payload.is_enabled !== undefined) provider.enabled = Boolean(payload.is_enabled);
    provider.status = provider.enabled ? 'configured_unverified' : 'disabled';
    provider.verification_status = 'unverified';
    provider.verification_checked_at = null;
    provider.verification_model = null;
    provider.verification_request_id = null;
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(provider),
    });
  });

  await page.route('**/api/ai/providers/openai/verify*', async (route) => {
    const provider = state.providers.find((item) => item.provider_key === 'openai');
    const selected = new URL(route.request().url()).searchParams.get('model') || OPENAI_MODEL;
    provider.status = 'connected';
    provider.verification_status = 'connected';
    provider.verification_checked_at = new Date().toISOString();
    provider.verification_model = selected;
    provider.verification_request_id = 'openai-verify-1';
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        provider_key: 'openai',
        model_id: selected,
        status: 'connected',
        verified: true,
        request_id: 'openai-verify-1',
        usage: {
          input_tokens: 4,
          output_tokens: 1,
          reasoning_tokens: 1,
          total_tokens: 5,
        },
        checked_at: new Date().toISOString(),
        usage_recorded: true,
        message: 'OpenAI responded successfully to a minimal verification request. The request may have incurred API usage charges.',
      }),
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
                message: 'OpenAI rate limit reached. Wait before retrying.',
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
            send(controller, 'start', { request_id: 'browser-openai-stream-1' });
            send(controller, 'delta', { delta: 'Hello ' });
            if (window.__novaStreamMode === 'slow') {
              send(controller, 'delta', { delta: 'partial' });
              if (options.signal) {
                options.signal.addEventListener('abort', () => {
                  window.__novaAborted = true;
                  try {
                    controller.error(new DOMException('Aborted', 'AbortError'));
                  } catch (error) {
                    // Stream may already be closed.
                  }
                }, { once: true });
              }
              return;
            }
            setTimeout(() => send(controller, 'delta', { delta: 'OpenAI' }), 30);
            setTimeout(() => {
              send(controller, 'usage', {
                usage: {
                  input_tokens: 5,
                  output_tokens: 2,
                  reasoning_tokens: 1,
                  total_tokens: 7,
                },
                request_id: 'browser-openai-stream-1',
              });
              send(controller, 'done', {
                request_id: 'browser-openai-stream-1',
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

test.describe('Phase 3C OpenAI and Nova integration', () => {
  test('owner configures and verifies OpenAI independently from Gemini', async ({ page }) => {
    const state = providerState({
      openAIConfigured: false,
      openAIEnabled: false,
      openAIStatus: 'not_configured',
      allowedModels: [],
    });
    await mockOpenAIProviderState(page, state);
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#settings');
    await page.waitForSelector('.settings-cards-grid');
    await page.locator('.settings-card', { hasText: 'AI Providers' }).click();

    const body = page.locator('#ai-providers-body');
    await expect(body).toContainText('OpenAI');
    await expect(body).toContainText('GPT-6.2 Sol');
    await expect(body).toContainText('reasoning');
    await expect(body).toContainText('store=false');
    await expect(body).toContainText('abuse-monitoring');
    const openAICard = page.locator('.card', { has: page.locator('#ai-verify-model-openai') });
    await expect(openAICard.getByRole('button', { name: 'Verify connection' })).toBeDisabled();

    await page.locator('input[data-ai-provider="openai"][value="gpt-6.2-sol"]').check();
    await page.locator('#ai-enabled-openai').check();
    await page.locator('#ai-key-openai').fill('sk-phase3c-browser-credential');
    await openAICard.getByRole('button', { name: 'Save provider' }).click();
    await expect(page.locator('.toast', { hasText: 'Provider settings saved.' }).last()).toBeVisible();
    await expect(openAICard).toContainText('unverified');
    await expect(page.locator('#ai-key-openai')).toHaveValue('');

    await openAICard.getByRole('button', { name: 'Verify connection' }).click();
    const verifyToast = page.locator('.toast', { hasText: 'OpenAI responded successfully' }).last();
    await expect(verifyToast).toBeVisible();
    await expect(verifyToast).toContainText('incurred API usage charges');
    await expect(openAICard).toContainText('Connected');
    await expect(openAICard).toContainText('openai-verify-1');

    const memberContext = await page.context().browser().newContext();
    const memberPage = await memberContext.newPage();
    await mockOpenAIProviderState(memberPage, providerState({ canManage: false }));
    await login(memberPage, USERS.member.email, { choose: WORKSPACES.alpha });
    await memberPage.goto('/#settings');
    await memberPage.waitForSelector('.settings-cards-grid');
    await memberPage.locator('.settings-card', { hasText: 'AI Providers' }).click();
    const memberBody = memberPage.locator('#ai-providers-body');
    await expect(memberBody).toContainText('OpenAI');
    await expect(memberPage.locator('#ai-key-openai')).toHaveCount(0);
    await expect(memberPage.getByRole('button', { name: 'Save provider' })).toHaveCount(0);
    await expect(memberBody).toContainText('Provider credentials are managed by the Owner or Admin');
    await memberContext.close();
  });

  test('OpenAI streams, switches approved models, cancels and surfaces safe errors', async ({ page }) => {
    const state = providerState();
    await mockOpenAIProviderState(page, state);
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#mission-control');
    await page.waitForSelector('#nova-mode-select');
    await page.waitForFunction(() => {
      const option = document.getElementById('nova-mode-openai-option');
      return option && !option.disabled;
    });
    await installFakeNovaTransport(page);

    await page.selectOption('#nova-mode-select', 'openai');
    await expect(page.locator('#nova-mode-note')).toContainText('OpenAI is connected');
    await expect(page.locator('#nova-provider-privacy-note')).toContainText('abuse-monitoring');
    await page.fill('#nova-source-text', 'Synthetic OpenAI source text for a VFX producer.');
    await page.fill('#nova-chat-input', 'Write a short OpenAI follow-up.');
    await page.click('#nova-send-btn');
    await expect(page.locator('.copilot-response-body')).toContainText('Hello OpenAI');
    let payload = await page.evaluate(() => window.__novaFetchPayloads.at(-1).payload);
    expect(payload.mode).toBe('provider');
    expect(payload.provider).toBe('openai');
    expect(payload.model).toBe(OPENAI_MODEL);
    expect(payload.source_text).toContain('Synthetic OpenAI source text');
    expect(payload.entity_id).toBeUndefined();

    await page.selectOption('#nova-model-select', OPENAI_ALT);
    await page.fill('#nova-chat-input', 'Try the alternate OpenAI model.');
    await page.click('#nova-send-btn');
    await expect(page.locator('.copilot-response-body')).toContainText('Hello OpenAI');
    payload = await page.evaluate(() => window.__novaFetchPayloads.at(-1).payload);
    expect(payload.model).toBe(OPENAI_ALT);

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
    await page.fill('#nova-chat-input', 'Trigger an OpenAI provider error.');
    await page.click('#nova-send-btn');
    await expect(page.locator('#nova-stream-error')).toContainText('OpenAI rate limit reached');
  });

  test('member selection exposes only approved OpenAI models', async ({ page }) => {
    const state = providerState({
      canManage: false,
      allowedModels: [OPENAI_MODEL],
    });
    await mockOpenAIProviderState(page, state);
    await login(page, USERS.member.email, { choose: WORKSPACES.alpha });
    await page.goto('/#relationships');
    await page.waitForSelector('.detail-workspace-panel');
    await page.waitForSelector('#nova-mode-select');
    await page.waitForFunction(() => {
      const option = document.getElementById('nova-mode-openai-option');
      return option && !option.disabled;
    });
    await page.selectOption('#nova-mode-select', 'openai');
    await expect(page.locator('#nova-model-select')).toHaveValue(OPENAI_MODEL);
    await expect(page.locator('#nova-model-select option')).toHaveCount(1);
  });
});
