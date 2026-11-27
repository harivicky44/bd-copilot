const {
  test, expect, USERS, WORKSPACES, login,
} = require('./fixtures');

const CLAUDE_MODEL = 'claude-sonnet-5-5';
const CLAUDE_ALT = 'claude-opus-5-5';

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
    max_context_tokens: 1000000,
    max_output_tokens: 128000,
  };
}

function providerState({
  canManage = true,
  claudeConfigured = true,
  claudeEnabled = true,
  claudeStatus = 'connected',
  allowedModels = [CLAUDE_MODEL, CLAUDE_ALT],
} = {}) {
  return {
    encryption: {
      configured: true,
      active_key_version: 1,
      available_key_versions: [1],
      message: 'Workspace credentials are encrypted with authenticated encryption.',
    },
    notice: 'Mock Claude provider state for the Phase 3D browser test. There is no automatic provider fallback.',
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
        configured: false,
        enabled: false,
        status: 'not_configured',
        credential_updated_at: null,
        credential_format_hint: 'Paste an OpenAI API key.',
        allowed_models: [],
        available_models: [],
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
        verification_note: 'Verification performs one minimal OpenAI Responses request. No CRM data is sent.',
      },
      {
        provider_key: 'anthropic',
        display_name: 'Anthropic Claude',
        description: 'Anthropic Claude through the Messages API. Cloud-hosted only.',
        configured: claudeConfigured,
        enabled: claudeConfigured && claudeEnabled,
        status: claudeConfigured ? claudeStatus : 'not_configured',
        credential_updated_at: claudeConfigured ? new Date().toISOString() : null,
        credential_format_hint: 'Paste an Anthropic API key.',
        allowed_models: claudeConfigured ? allowedModels : [],
        available_models: [
          modelDescriptor(CLAUDE_MODEL, 'Claude Sonnet 5.5', 'Recommended general-purpose model.'),
          modelDescriptor(CLAUDE_ALT, 'Claude Opus 5.5', 'Complex analysis model.'),
        ],
        can_manage: canManage,
        can_use: true,
        recommended_default_model: CLAUDE_MODEL,
        verification_available: true,
        generation_available: true,
        verification_status: claudeStatus === 'connected' ? 'connected' : 'unverified',
        verification_checked_at: claudeStatus === 'connected' ? new Date().toISOString() : null,
        verification_model: claudeStatus === 'connected' ? CLAUDE_MODEL : null,
        verification_request_id: claudeStatus === 'connected' ? 'claude-verify-1' : null,
        verification_error_code: null,
        verification_error_message: null,
        verification_note: 'Verification performs one minimal Claude Messages request. It may incur API charges. No CRM data is sent. Anthropic retention depends on the organisation agreement and must not be assumed zero; Claude Fable 5.2 requires 30-day retention.',
      },
    ],
  };
}

async function mockClaudeProviderState(page, state) {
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

  await page.route('**/api/ai/providers/anthropic', async (route) => {
    if (route.request().method() !== 'PUT') {
      await route.continue();
      return;
    }
    const payload = route.request().postDataJSON();
    const provider = state.providers.find((item) => item.provider_key === 'anthropic');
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

  await page.route('**/api/ai/providers/anthropic/verify*', async (route) => {
    const provider = state.providers.find((item) => item.provider_key === 'anthropic');
    const selected = new URL(route.request().url()).searchParams.get('model') || CLAUDE_MODEL;
    provider.status = 'connected';
    provider.verification_status = 'connected';
    provider.verification_checked_at = new Date().toISOString();
    provider.verification_model = selected;
    provider.verification_request_id = 'claude-verify-1';
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        provider_key: 'anthropic',
        model_id: selected,
        status: 'connected',
        verified: true,
        request_id: 'claude-verify-1',
        usage: {
          input_tokens: 4,
          output_tokens: 1,
          reasoning_tokens: 1,
          cache_creation_input_tokens: 2,
          cache_read_input_tokens: 1,
          total_tokens: 8,
        },
        checked_at: new Date().toISOString(),
        usage_recorded: true,
        message: 'Claude responded successfully to a minimal verification request. The request may have incurred API usage charges.',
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
                message: 'Claude rate limit reached. Wait before retrying.',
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
            send(controller, 'start', { request_id: 'browser-claude-stream-1' });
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
            setTimeout(() => send(controller, 'delta', { delta: 'Claude' }), 30);
            setTimeout(() => {
              send(controller, 'usage', {
                usage: {
                  input_tokens: 5,
                  output_tokens: 2,
                  cache_creation_input_tokens: 2,
                  cached_input_tokens: 1,
                  reasoning_tokens: 1,
                  total_tokens: 10,
                },
                request_id: 'browser-claude-stream-1',
              });
              send(controller, 'done', {
                request_id: 'browser-claude-stream-1',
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

test.describe('Phase 3D Claude and Nova integration', () => {
  test('owner configures and verifies Claude with retention disclosures', async ({ page }) => {
    const state = providerState({
      claudeConfigured: false,
      claudeEnabled: false,
      claudeStatus: 'not_configured',
      allowedModels: [],
    });
    await mockClaudeProviderState(page, state);
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#settings');
    await page.waitForSelector('.settings-cards-grid');
    await page.locator('.settings-card', { hasText: 'AI Providers' }).click();

    const body = page.locator('#ai-providers-body');
    await expect(body).toContainText('Anthropic Claude');
    await expect(body).toContainText('Claude Sonnet 5.5');
    await expect(body).toContainText('Claude Opus 5.5');
    await expect(body).toContainText('30-day retention');
    await expect(body).toContainText('must not be assumed zero');
    const claudeCard = page.locator('.card', { has: page.locator('#ai-verify-model-anthropic') });
    await expect(claudeCard.getByRole('button', { name: 'Verify connection' })).toBeDisabled();

    await page.locator('input[data-ai-provider="anthropic"][value="claude-sonnet-5-5"]').check();
    await page.locator('#ai-enabled-anthropic').check();
    await page.locator('#ai-key-anthropic').fill('sk-ant-phase3d-browser-credential');
    await claudeCard.getByRole('button', { name: 'Save provider' }).click();
    await expect(page.locator('.toast', { hasText: 'Provider settings saved.' }).last()).toBeVisible();
    await expect(claudeCard).toContainText('unverified');
    await expect(page.locator('#ai-key-anthropic')).toHaveValue('');

    await claudeCard.getByRole('button', { name: 'Verify connection' }).click();
    const verifyToast = page.locator('.toast', { hasText: 'Claude responded successfully' }).last();
    await expect(verifyToast).toBeVisible();
    await expect(verifyToast).toContainText('incurred API usage charges');
    await expect(claudeCard).toContainText('Connected');
    await expect(claudeCard).toContainText('claude-verify-1');

    const memberContext = await page.context().browser().newContext();
    const memberPage = await memberContext.newPage();
    await mockClaudeProviderState(memberPage, providerState({ canManage: false }));
    await login(memberPage, USERS.member.email, { choose: WORKSPACES.alpha });
    await memberPage.goto('/#settings');
    await memberPage.waitForSelector('.settings-cards-grid');
    await memberPage.locator('.settings-card', { hasText: 'AI Providers' }).click();
    const memberBody = memberPage.locator('#ai-providers-body');
    await expect(memberBody).toContainText('Anthropic Claude');
    await expect(memberPage.locator('#ai-key-anthropic')).toHaveCount(0);
    await expect(memberPage.getByRole('button', { name: 'Save provider' })).toHaveCount(0);
    await expect(memberBody).toContainText('Provider credentials are managed by the Owner or Admin');
    await memberContext.close();
  });

  test('Claude streams, switches approved models, cancels and surfaces safe errors', async ({ page }) => {
    const state = providerState();
    await mockClaudeProviderState(page, state);
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#mission-control');
    await page.waitForSelector('#nova-mode-select');
    await page.waitForFunction(() => {
      const option = document.getElementById('nova-mode-anthropic-option');
      return option && !option.disabled;
    });
    await installFakeNovaTransport(page);

    await page.selectOption('#nova-mode-select', 'anthropic');
    await expect(page.locator('#nova-mode-note')).toContainText('Anthropic Claude is connected');
    await expect(page.locator('#nova-provider-privacy-note')).toContainText('30-day retention');
    await page.fill('#nova-source-text', 'Synthetic Claude source text for a VFX producer.');
    await page.fill('#nova-chat-input', 'Write a short Claude follow-up.');
    await page.click('#nova-send-btn');
    await expect(page.locator('.copilot-response-body')).toContainText('Hello Claude');
    let payload = await page.evaluate(() => window.__novaFetchPayloads.at(-1).payload);
    expect(payload.mode).toBe('provider');
    expect(payload.provider).toBe('anthropic');
    expect(payload.model).toBe(CLAUDE_MODEL);
    expect(payload.source_text).toContain('Synthetic Claude source text');
    expect(payload.entity_id).toBeUndefined();

    await page.selectOption('#nova-model-select', CLAUDE_ALT);
    await page.fill('#nova-chat-input', 'Try the alternate Claude model.');
    await page.click('#nova-send-btn');
    await expect(page.locator('.copilot-response-body')).toContainText('Hello Claude');
    payload = await page.evaluate(() => window.__novaFetchPayloads.at(-1).payload);
    expect(payload.model).toBe(CLAUDE_ALT);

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
    await page.fill('#nova-chat-input', 'Trigger a Claude provider error.');
    await page.click('#nova-send-btn');
    await expect(page.locator('#nova-stream-error')).toContainText('Claude rate limit reached');
  });

  test('member selection exposes only approved Claude models', async ({ page }) => {
    const state = providerState({
      canManage: false,
      allowedModels: [CLAUDE_MODEL],
    });
    await mockClaudeProviderState(page, state);
    await login(page, USERS.member.email, { choose: WORKSPACES.alpha });
    await page.goto('/#relationships');
    await page.waitForSelector('.detail-workspace-panel');
    await page.waitForSelector('#nova-mode-select');
    await page.waitForFunction(() => {
      const option = document.getElementById('nova-mode-anthropic-option');
      return option && !option.disabled;
    });
    await page.selectOption('#nova-mode-select', 'anthropic');
    await expect(page.locator('#nova-model-select')).toHaveValue(CLAUDE_MODEL);
    await expect(page.locator('#nova-model-select option')).toHaveCount(1);
  });
});
