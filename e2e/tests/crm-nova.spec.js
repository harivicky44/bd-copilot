const {
  test, expect, USERS, WORKSPACES, login,
} = require('./fixtures');

const GEMINI_MODEL = 'gemini-4-hydrogen';

function providerState({ effective = true, canManage = true } = {}) {
  const crm = effective
    ? {
      provider_key: 'gemini',
      policy_version: 'gemini-crm-context-2026-11-27',
      policy_title: 'Google Gemini paid-tier CRM context policy',
      approved: true,
      enabled: true,
      effective: true,
      status: 'active',
      blocked_reason: null,
      approved_models: [GEMINI_MODEL],
      terms_acknowledged: true,
      retention_acknowledged: true,
      paid_tier_acknowledged: true,
      model_retention_acknowledged: false,
      approved_at: new Date().toISOString(),
      approved_by_user_id: 1,
      expires_at: new Date(Date.now() + 86400000 * 365).toISOString(),
      revoked_at: null,
      requires_paid_tier: true,
      requires_retention: true,
      requires_model_retention: false,
    }
    : {
      provider_key: 'gemini',
      policy_version: 'gemini-crm-context-2026-11-27',
      policy_title: 'Google Gemini paid-tier CRM context policy',
      approved: false,
      enabled: false,
      effective: false,
      status: 'not_approved',
      blocked_reason: 'No Owner/Admin CRM-context approval is recorded.',
      approved_models: [],
      terms_acknowledged: false,
      retention_acknowledged: false,
      paid_tier_acknowledged: false,
      model_retention_acknowledged: false,
      approved_at: null,
      approved_by_user_id: null,
      expires_at: null,
      revoked_at: null,
      requires_paid_tier: true,
      requires_retention: true,
      requires_model_retention: false,
    };
  return {
    encryption: {
      configured: true,
      active_key_version: 1,
      available_key_versions: [1],
      message: 'Workspace credentials are encrypted with authenticated encryption.',
    },
    notice: 'Mock CRM-aware provider state for the Phase 3E browser test.',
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
        status: 'connected',
        credential_updated_at: new Date().toISOString(),
        credential_format_hint: 'Paste a Google AI Studio / Gemini API key.',
        provider_workspace_id: null,
        allowed_models: [GEMINI_MODEL],
        available_models: [
          {
            model_id: GEMINI_MODEL,
            display_name: 'Gemini 4 Hydrogen',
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
            max_context_tokens: 1048576,
            max_output_tokens: 65536,
          },
        ],
        can_manage: canManage,
        can_use: true,
        recommended_default_model: GEMINI_MODEL,
        verification_available: true,
        generation_available: true,
        verification_status: 'connected',
        verification_checked_at: new Date().toISOString(),
        verification_model: GEMINI_MODEL,
        verification_request_id: 'verify-phase3e',
        verification_error_code: null,
        verification_error_message: null,
        verification_note: 'Verification performs one minimal Gemini generation request. No CRM data is sent.',
        crm_context: crm,
      },
      {
        provider_key: 'openai',
        display_name: 'OpenAI',
        description: 'OpenAI through the Responses API.',
        configured: false,
        enabled: false,
        status: 'not_configured',
        credential_updated_at: null,
        credential_format_hint: 'Paste an OpenAI API key.',
        provider_workspace_id: null,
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
        verification_note: 'OpenAI verification requires a configured credential.',
        crm_context: {
          provider_key: 'openai',
          policy_version: 'openai-crm-context-2026-11-27',
          policy_title: 'OpenAI API CRM context policy',
          approved: false,
          enabled: false,
          effective: false,
          status: 'not_approved',
          blocked_reason: 'No Owner/Admin approval.',
          approved_models: [],
          terms_acknowledged: false,
          retention_acknowledged: false,
          paid_tier_acknowledged: false,
          model_retention_acknowledged: false,
          approved_at: null,
          approved_by_user_id: null,
          expires_at: null,
          revoked_at: null,
          requires_paid_tier: false,
          requires_retention: true,
          requires_model_retention: false,
        },
      },
      {
        provider_key: 'anthropic',
        display_name: 'Anthropic Claude',
        description: 'Anthropic Claude through the Messages API.',
        configured: false,
        enabled: false,
        status: 'not_configured',
        credential_updated_at: null,
        credential_format_hint: 'Paste an Anthropic API key.',
        provider_workspace_id: null,
        allowed_models: [],
        available_models: [],
        can_manage: canManage,
        can_use: true,
        recommended_default_model: 'claude-sonnet-5-5',
        verification_available: true,
        generation_available: true,
        verification_status: 'not_configured',
        verification_checked_at: null,
        verification_model: null,
        verification_request_id: null,
        verification_error_code: null,
        verification_error_message: null,
        verification_note: 'Claude verification requires a configured credential.',
        crm_context: {
          provider_key: 'anthropic',
          policy_version: 'anthropic-crm-context-2026-11-27',
          policy_title: 'Anthropic Claude CRM context policy',
          approved: false,
          enabled: false,
          effective: false,
          status: 'not_approved',
          blocked_reason: 'No Owner/Admin approval.',
          approved_models: [],
          terms_acknowledged: false,
          retention_acknowledged: false,
          paid_tier_acknowledged: false,
          model_retention_acknowledged: false,
          approved_at: null,
          approved_by_user_id: null,
          expires_at: null,
          revoked_at: null,
          requires_paid_tier: false,
          requires_retention: true,
          requires_model_retention: true,
        },
      },
    ],
  };
}

const previewContext = {
  scope: 'selected',
  record_type: 'lead',
  record_id: 1,
  category: 'lead',
  categories: ['profile', 'notes', 'activities', 'opportunities', 'tasks'],
  policy_version: 'gemini-crm-context-2026-11-27',
  policy_status: 'active',
  sources: [
    {
      record_type: 'lead',
      record_id: 1,
      label: 'Lead: Jordan Lee',
      route: '#relationships?id=1',
      occurred_at: new Date().toISOString(),
      fields: ['full_name', 'relationship_stage', 'next_follow_up_at'],
    },
    {
      record_type: 'opportunity',
      record_id: 7,
      label: 'Opportunity: Acme spring campaign',
      route: '#opportunities?id=7',
      occurred_at: new Date().toISOString(),
      fields: ['title', 'stage', 'estimated_value', 'currency'],
    },
  ],
  record_count: 2,
  estimated_chars: 320,
  fingerprint: 'phase3e-preview-fingerprint',
  sensitive_fields_excluded: ['lead.email', 'lead.phone', 'lead.linkedin_url'],
  truncated: false,
};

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
  await page.route('**/api/ai/context-policies/gemini', async (route) => {
    if (route.request().method() !== 'PUT') {
      await route.continue();
      return;
    }
    const gemini = state.providers[0];
    gemini.crm_context = {
      ...gemini.crm_context,
      approved: true,
      enabled: true,
      effective: true,
      status: 'active',
      blocked_reason: null,
      approved_models: [GEMINI_MODEL],
      terms_acknowledged: true,
      retention_acknowledged: true,
      paid_tier_acknowledged: true,
      approved_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 86400000 * 365).toISOString(),
    };
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(gemini.crm_context),
    });
  });
  await page.route('**/api/ai/context/preview', async (route) => {
    const payload = route.request().postDataJSON();
    const includeFreeText = Boolean(payload.include_free_text);
    const redactSensitive = payload.redact_sensitive !== false;
    const context = {
      ...previewContext,
      include_free_text: includeFreeText,
      free_text_included: includeFreeText,
      redaction_enabled: redactSensitive,
      free_text_excluded_fields: includeFreeText ? [] : ['lead.notes', 'activity.description'],
      redactions: includeFreeText && redactSensitive
        ? [
          { record_type: 'lead', record_id: 1, field: 'notes', category: 'email', count: 1 },
          { record_type: 'activity', record_id: 2, field: 'description', category: 'phone', count: 1 },
        ]
        : includeFreeText
          ? [
            { record_type: 'lead', record_id: 1, field: 'notes', category: 'email', count: 1 },
          ]
          : [],
      redacted_count: includeFreeText ? 2 : 0,
      unredacted_confirmation_required: includeFreeText && !redactSensitive,
      fingerprint: includeFreeText
        ? `phase3f-${redactSensitive ? 'redacted' : 'unredacted'}-fingerprint`
        : previewContext.fingerprint,
    };
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ status: 'success', context }),
    });
  });
}

async function installFakeNovaTransport(page) {
  await page.evaluate(() => {
    const originalFetch = window.fetch.bind(window);
    window.__novaCrmPayloads = [];
    window.fetch = async (url, options = {}) => {
      const target = String(url);
      if (target.includes('/api/ai/chat/stream')) {
        const payload = options.body ? JSON.parse(options.body) : null;
        window.__novaCrmPayloads.push(payload);
        const encoder = new TextEncoder();
        const send = (controller, type, data) => {
          controller.enqueue(
            encoder.encode(`event: ${type}\ndata: ${JSON.stringify({ type, ...data })}\n\n`),
          );
        };
        const stream = new ReadableStream({
          start(controller) {
            send(controller, 'start', { request_id: 'browser-crm-stream-1' });
            send(controller, 'delta', { delta: 'Grounded CRM answer.' });
            setTimeout(() => {
              send(controller, 'usage', {
                usage: { input_tokens: 20, output_tokens: 8, total_tokens: 28 },
                request_id: 'browser-crm-stream-1',
              });
              send(controller, 'done', {
                request_id: 'browser-crm-stream-1',
                usage_recorded: true,
                sources: [
                  {
                    record_type: 'lead',
                    record_id: 1,
                    label: 'Lead: Jordan Lee',
                    route: '#relationships?id=1',
                    occurred_at: new Date().toISOString(),
                  },
                  {
                    record_type: 'opportunity',
                    record_id: 7,
                    label: 'Opportunity: Acme spring campaign',
                    route: '#opportunities?id=7',
                    occurred_at: new Date().toISOString(),
                  },
                ],
                context: {
                  scope: 'selected',
                  category: 'lead',
                  record_count: 2,
                  fingerprint: 'phase3e-preview-fingerprint',
                },
              });
              controller.close();
            }, 30);
          },
        });
        return new Response(stream, {
          status: 200,
          headers: { 'Content-Type': 'text/event-stream' },
        });
      }
      return originalFetch(url, options);
    };
  });
}

test.describe('Phase 3E CRM-aware Nova', () => {
  test('owner approves CRM context, previews records and receives source references', async ({ page }) => {
    const state = providerState({ effective: false });
    await mockProviderState(page, state);
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#settings');
    await page.waitForSelector('.settings-cards-grid');
    await page.locator('.settings-card', { hasText: 'AI Providers' }).click();
    const card = page.locator('.card', { has: page.locator('#ai-context-terms-gemini') });
    await expect(card).toContainText('CRM context approval');
    await expect(card).toContainText('CRM context not approved');
    await page.locator('input[data-ai-context-model="gemini"][value="gemini-4-hydrogen"]').check();
    await page.locator('#ai-context-terms-gemini').check();
    await page.locator('#ai-context-retention-gemini').check();
    await page.locator('#ai-context-paid-gemini').check();
    await card.getByRole('button', { name: 'Approve CRM context' }).click();
    await expect(page.locator('.toast', { hasText: 'CRM context approval saved.' }).last()).toBeVisible();
    await expect(card).toContainText('Approved · active');
    await page.evaluate(() => DrawerManager.close());

    await page.goto('/#relationships');
    await page.waitForSelector('.detail-workspace-panel');
    await page.waitForSelector('#nova-mode-select');
    await page.waitForFunction(() => {
      const option = document.getElementById('nova-mode-gemini-option');
      return option && !option.disabled;
    });
    await installFakeNovaTransport(page);
    await page.selectOption('#nova-mode-select', 'gemini');
    await expect(page.locator('#nova-crm-context-panel')).toContainText('CRM context available');
    await page.getByRole('button', { name: 'Preview CRM context' }).click();
    await expect(page.locator('#nova-crm-context-panel')).toContainText('2 record(s)');
    await expect(page.locator('#nova-crm-context-panel')).toContainText('Lead: Jordan Lee');
    await page.getByRole('button', { name: 'Use this context' }).click();
    await expect(page.locator('#nova-crm-context-panel')).toContainText('Context approved for the next send.');
    await page.fill('#nova-chat-input', 'Summarize this lead.');
    await page.click('#nova-send-btn');
    await expect(page.locator('.copilot-response-body')).toContainText('Grounded CRM answer.');
    await expect(page.locator('#nova-sources')).toContainText('Lead: Jordan Lee');
    await expect(page.locator('#nova-sources')).toContainText('Opportunity: Acme spring campaign');
    const link = page.locator('#nova-sources a', { hasText: 'Lead: Jordan Lee' });
    await expect(link).toHaveAttribute('href', '#relationships?id=1');
    const payload = await page.evaluate(() => window.__novaCrmPayloads.at(-1));
    expect(payload.crm_context).toBe(true);
    expect(payload.context_scope).toBe('selected');
    expect(payload.context_fingerprint).toBe('phase3e-preview-fingerprint');
    expect(payload.entity_id).toBeTruthy();
  });

  test('CRM context remains unavailable without Owner/Admin approval', async ({ page }) => {
    const state = providerState({ effective: false });
    await mockProviderState(page, state);
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#relationships');
    await page.waitForSelector('.detail-workspace-panel');
    await page.waitForSelector('#nova-mode-select');
    await page.waitForFunction(() => {
      const option = document.getElementById('nova-mode-gemini-option');
      return option && !option.disabled;
    });
    await page.selectOption('#nova-mode-select', 'gemini');
    await expect(page.locator('#nova-crm-context-panel')).toContainText('CRM context unavailable');
    await expect(page.getByRole('button', { name: 'Preview CRM context' })).toHaveCount(0);
    await expect(page.locator('#nova-provider-privacy-note')).toContainText('separately approved');
  });

  test('member can preview approved context but sees no approval controls', async ({ page }) => {
    const state = providerState({ effective: true, canManage: false });
    await mockProviderState(page, state);
    await login(page, USERS.member.email, { choose: WORKSPACES.alpha });
    await page.goto('/#settings');
    await page.waitForSelector('.settings-cards-grid');
    await page.locator('.settings-card', { hasText: 'AI Providers' }).click();
    const body = page.locator('#ai-providers-body');
    await expect(body).toContainText('CRM context:');
    await expect(body).toContainText('Approved · active');
    await expect(page.locator('#ai-context-terms-gemini')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Approve CRM context' })).toHaveCount(0);
  });

  test('free-text context requires redaction or explicit unredacted confirmation', async ({ page }) => {
    const state = providerState({ effective: true });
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
    await page.locator('#nova-crm-free-text').check();
    await page.locator('#nova-crm-redact').uncheck();
    await page.getByRole('button', { name: 'Preview CRM context' }).click();
    const panel = page.locator('#nova-crm-context-panel');
    await expect(panel).toContainText('Sensitive-pattern detections');
    await expect(panel).toContainText('email');
    await expect(page.locator('#nova-crm-unredacted')).toBeVisible();
    await page.getByRole('button', { name: 'Use this context' }).click();
    await expect(page.locator('.toast', { hasText: 'Review and confirm the unredacted sensitive content' }).last()).toBeVisible();
    await page.locator('#nova-crm-unredacted').check();
    await page.getByRole('button', { name: 'Use this context' }).click();
    await expect(panel).toContainText('Context approved for the next send.');
    await page.fill('#nova-chat-input', 'Summarize the recorded relationship.');
    await page.click('#nova-send-btn');
    await expect(page.locator('.copilot-response-body')).toContainText('Grounded CRM answer.');
    const payload = await page.evaluate(() => window.__novaCrmPayloads.at(-1));
    expect(payload.include_free_text).toBe(true);
    expect(payload.redact_sensitive).toBe(false);
    expect(payload.confirm_unredacted_sensitive).toBe(true);
    expect(payload.context_fingerprint).toBe('phase3f-unredacted-fingerprint');
  });
});
