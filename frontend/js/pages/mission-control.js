// Page 1: Mission Control (Dashboard)
class MissionControlPage {
  static async render(container, params = {}) {
    NovaCopilotComponent.setContext('mission_control');

    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Loading Mission Control...</p>
      </div>
    `;

    try {
      const data = await ApiService.getDashboard(params.period || 'This Week');
      this.renderContent(container, data);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Mission Control</h3>
          <p style="font-size: 12px; margin-top: 6px;">${err.message}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="MissionControlPage.render(document.getElementById('main-workspace'))">Retry</button>
        </div>
      `;
    }
  }

  static renderContent(container, data) {
    const today = new Date().toLocaleDateString('en-US', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });

    container.innerHTML = `
      <div class="page-header-block">
        <h1 class="page-main-title">Good Morning, Demo! 👋</h1>
        <p class="page-subtitle">${today}</p>
      </div>

      <!-- Today's Mission Banner -->
      <div class="mission-banner-card">
        <div class="mission-kpis-wrap">
          <div class="mission-kpi-item">
            <div class="mission-kpi-icon purple">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path><circle cx="12" cy="7" r="4"></circle></svg>
            </div>
            <div class="mission-kpi-data">
              <span class="mission-kpi-value">${data.today_mission.follow_ups_due}</span>
              <span class="mission-kpi-label">Follow-ups</span>
              <span class="mission-kpi-sub">Due Today</span>
            </div>
          </div>

          <div class="mission-kpi-item">
            <div class="mission-kpi-icon amber">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>
            </div>
            <div class="mission-kpi-data">
              <span class="mission-kpi-value">${data.today_mission.new_replies}</span>
              <span class="mission-kpi-label">New Replies</span>
              <span class="mission-kpi-sub">Unread</span>
            </div>
          </div>

          <div class="mission-kpi-item">
            <div class="mission-kpi-icon green">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
            </div>
            <div class="mission-kpi-data">
              <span class="mission-kpi-value">${data.today_mission.intro_calls_scheduled}</span>
              <span class="mission-kpi-label">Intro Call</span>
              <span class="mission-kpi-sub">Scheduled</span>
            </div>
          </div>

          <div class="mission-kpi-item">
            <div class="mission-kpi-icon pink">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line><polyline points="10 9 9 9 8 9"></polyline></svg>
            </div>
            <div class="mission-kpi-data">
              <span class="mission-kpi-value">${data.today_mission.proposals_due}</span>
              <span class="mission-kpi-label">Proposal Due</span>
              <span class="mission-kpi-sub">This Week</span>
            </div>
          </div>
        </div>

        <div class="mission-action-cta">
          <div class="focus-time-badge">
            <span class="focus-time-label">Estimated Focus Time</span>
            <span class="focus-time-val">${data.today_mission.estimated_focus_time}</span>
          </div>
          <button class="btn btn-primary" onclick="window.location.hash='#relationships?stage=follow_up'">
            <span>Start Working</span>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
          </button>
        </div>
      </div>

      <!-- 3-Column Mission Grid -->
      <div class="dashboard-grid">
        <!-- 1. Pipeline Snapshot -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">
              <span>PIPELINE SNAPSHOT</span>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="var(--text-subtle)" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
            </h3>
            <span style="font-size: 11px; color: var(--text-muted); font-weight: 600;">This Week ▾</span>
          </div>
          <div class="card-body">
            <div class="pipeline-snapshot-grid">
              ${data.pipeline_snapshot.map(item => `
                <div class="pipeline-pill-card" onclick="window.location.hash='#relationships?stage=${item.stage_key}'">
                  <div class="pipeline-pill-label" title="${item.stage_label}">${item.stage_label}</div>
                  <div class="pipeline-pill-count">${item.count}</div>
                </div>
              `).join('')}
            </div>
            <div style="margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--border-light);">
              <a href="#relationships" style="font-size: 12px; font-weight: 700; display: flex; align-items: center; gap: 4px;">
                <span>View Full Pipeline</span>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
              </a>
            </div>
          </div>
        </div>

        <!-- 2. Business Goals -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">
              <span>BUSINESS GOALS</span>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="var(--text-subtle)" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
            </h3>
            <span style="font-size: 11px; color: var(--text-muted); font-weight: 600;">This Week ▾</span>
          </div>
          <div class="card-body">
            <div class="goals-list">
              <!-- Goal 1: Intro Calls -->
              <div class="goal-item-row">
                <div class="goal-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"></path></svg></div>
                <div class="goal-info">
                  <div class="goal-top-line">
                    <span>Intro Calls <span class="goal-val-tag">(One per week)</span></span>
                    <span style="font-weight: 800;">4 / 4 <span style="color: #10B981; margin-left: 4px;">100%</span></span>
                  </div>
                  <div class="progress-bar-container">
                    <div class="progress-bar-fill progress-bar-success" style="width: 100%;"></div>
                  </div>
                </div>
                <div class="goal-check-circle completed">✓</div>
              </div>

              <!-- Goal 2: Test Projects -->
              <div class="goal-item-row">
                <div class="goal-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon></svg></div>
                <div class="goal-info">
                  <div class="goal-top-line">
                    <span>Test Projects <span class="goal-val-tag">(One per month)</span></span>
                    <span style="font-weight: 800;">0 / 1 <span style="color: var(--text-muted); margin-left: 4px;">0%</span></span>
                  </div>
                  <div class="progress-bar-container">
                    <div class="progress-bar-fill" style="width: 0%;"></div>
                  </div>
                </div>
                <div class="goal-check-circle"></div>
              </div>

              <!-- Goal 3: Revenue Target -->
              <div class="goal-item-row">
                <div class="goal-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="1" x2="12" y2="23"></line><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"></path></svg></div>
                <div class="goal-info">
                  <div class="goal-top-line">
                    <span>Revenue Target <span class="goal-val-tag">($20k per month)</span></span>
                    <span style="font-weight: 800;">$8,200 / $20,000 <span style="color: var(--primary); margin-left: 4px;">41%</span></span>
                  </div>
                  <div class="progress-bar-container">
                    <div class="progress-bar-fill" style="width: 41%;"></div>
                  </div>
                </div>
                <div class="goal-check-circle"></div>
              </div>

              <!-- Goal 4: Response Rate -->
              <div class="goal-item-row">
                <div class="goal-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg></div>
                <div class="goal-info">
                  <div class="goal-top-line">
                    <span>Response Rate <span class="goal-val-tag">(Target 40%)</span></span>
                    <span style="font-weight: 800;">38%</span>
                  </div>
                  <div class="progress-bar-container">
                    <div class="progress-bar-fill progress-bar-cyan" style="width: 38%;"></div>
                  </div>
                </div>
                <div class="goal-check-circle"></div>
              </div>
            </div>

            <div style="margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--border-light);">
              <a href="#reports" style="font-size: 12px; font-weight: 700; display: flex; align-items: center; gap: 4px;">
                <span>View Goals & Analytics</span>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
              </a>
            </div>
          </div>
        </div>

        <!-- 3. Action Items -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">
              <span>ACTION ITEMS</span>
            </h3>
            <button class="btn btn-sm btn-ghost" onclick="MissionControlPage.openNewTaskModal()">+ Add</button>
          </div>
          <div class="card-body">
            <div class="action-items-list">
              ${data.action_items.map(item => `
                <div class="action-item-row" onclick="window.location.hash='${item.target_route}?stage=${item.filter_param || ''}'">
                  <div class="action-item-left">
                    <span class="action-item-icon">
                      ${item.item_type.includes('follow') ? '⏰' : item.item_type.includes('repl') ? '💬' : item.item_type.includes('conn') ? '👥' : item.item_type.includes('meet') ? '📅' : '📄'}
                    </span>
                    <span class="action-item-title">${item.title}</span>
                  </div>
                  <span class="action-item-count-badge ${item.priority === 'Urgent' ? 'urgent' : ''}">${item.count}</span>
                </div>
              `).join('')}
            </div>

            <div style="margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--border-light);">
              <a href="javascript:void(0)" onclick="MissionControlPage.viewAllTasksModal()" style="font-size: 12px; font-weight: 700; display: flex; align-items: center; gap: 4px;">
                <span>View All Tasks</span>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
              </a>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  static async viewAllTasksModal() {
    try {
      const tasks = await ApiService.getTasks();
      ModalManager.open({
        title: 'All Active Tasks & Action Items',
        contentHtml: `
          <div style="display: flex; flex-direction: column; gap: 10px; max-height: 400px; overflow-y: auto;">
            ${tasks.map(t => `
              <div class="action-item-row" style="background: #FFFFFF; border: 1px solid var(--border-color);">
                <div>
                  <div style="font-weight: 700; font-size: 13px;">${t.title}</div>
                  <div style="font-size: 11px; color: var(--text-muted);">${t.description || 'No notes'} • Due: Today</div>
                </div>
                <div style="display: flex; align-items: center; gap: 8px;">
                  <span class="badge ${t.priority === 'Urgent' ? 'badge-high-priority' : 'badge-medium-priority'}">${t.priority}</span>
                  <button class="btn btn-sm btn-secondary" onclick="ApiService.updateTask(${t.id}, {status: 'Completed'}).then(() => { Toast.show('Task marked completed', 'success'); ModalManager.close(); })">Done</button>
                </div>
              </div>
            `).join('')}
          </div>
        `
      });
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }

  static openNewTaskModal() {
    ModalManager.open({
      title: 'Create New Task / Action Item',
      contentHtml: `
        <form id="new-task-form" onsubmit="event.preventDefault(); MissionControlPage.handleSaveTask();">
          <div class="form-group">
            <label class="form-label">Task Title</label>
            <input type="text" id="task-title" class="form-input" placeholder="e.g. Follow up on Demo Studio Bravo comp rate card" required />
          </div>
          <div class="form-group">
            <label class="form-label">Priority</label>
            <select id="task-priority" class="form-select">
              <option value="High">High</option>
              <option value="Urgent">Urgent</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Notes</label>
            <textarea id="task-desc" class="form-textarea" rows="3" placeholder="Additional details..."></textarea>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Task</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveTask() {
    const title = document.getElementById('task-title').value;
    const priority = document.getElementById('task-priority').value;
    const description = document.getElementById('task-desc').value;

    try {
      await ApiService.createTask({
        title,
        priority,
        description,
        status: 'Pending',
        lead_id: 1,
      });
      ModalManager.close();
      Toast.show('Task created successfully!', 'success');
      MissionControlPage.render(document.getElementById('main-workspace'));
    } catch (err) {
      Toast.show(err.message, 'error');
    }
  }
}

window.MissionControlPage = MissionControlPage;
