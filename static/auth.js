const authForm = document.querySelector('[data-auth-form]');

let phoneCountries = [];

const registrationSignOut = document.querySelector('[data-registration-sign-out]');

if (registrationSignOut) {
  registrationSignOut.addEventListener('click', async () => {
    registrationSignOut.disabled = true;
    try {
      await apiRequest('/api/logout', { method: 'POST' });
      window.location.assign(registrationSignOut.dataset.loginPath);
    } catch (error) {
      registrationSignOut.disabled = false;
      window.alert(error.message || 'The server could not be reached.');
    }
  });
}

async function apiRequest(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'The request could not be completed.');
  return data;
}

async function populatePhoneCountries(select) {
  const response = await fetch('/static/phone-countries.json');
  if (!response.ok) throw new Error('Could not load the country list.');
  phoneCountries = await response.json();
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = 'Select your country or region';
  placeholder.disabled = true;
  placeholder.selected = true;
  select.replaceChildren(placeholder);

  for (const country of phoneCountries) {
    const option = document.createElement('option');
    option.value = `${country.countryCode}|${country.dialCode}`;
    option.textContent = `${country.name} (${country.dialCode})`;
    select.append(option);
  }
}

function getStoredPhone(profile) {
  let countryCode = profile.mobile_country;
  let dialCode = profile.mobile_country_code;
  let number = profile.mobile_number;

  if (number.startsWith('+')) {
    const match = phoneCountries
      .filter((country) => number.startsWith(country.dialCode))
      .sort((left, right) => right.dialCode.length - left.dialCode.length)[0];
    if (match) {
      countryCode = match.countryCode;
      dialCode = match.dialCode;
      number = number.slice(match.dialCode.length);
    }
  }

  return { countryCode, dialCode, number };
}

const homePage = document.querySelector('[data-home-page]');

if (homePage) {
  const pageNames = {
    '/': ['home', 'OVERVIEW', 'Good training,'],
    '/club': ['club', 'COMMUNITY', 'Your club'],
    '/members': ['members', 'CLUB MANAGEMENT', 'Members'],
    '/calendar': ['calendar', 'CLUB UPDATES', 'Club calendar'],
    '/lesson-plans': ['lesson-plans', 'TRAINING RESOURCES', 'Lesson plans'],
    '/training': ['training', 'TRAINING', 'Training'],
    '/kata': ['kata', 'TECHNIQUE', 'Kata'],
    '/techniques': ['techniques', 'TECHNIQUE', 'Techniques'],
    '/kumite': ['kumite', 'SPARRING', 'Kumite'],
    '/feedback': ['feedback', 'COACH REVIEW', 'Personal feedback'],
    '/training-plan': ['training-plan', 'PROGRAMME', 'Training plan'],
    '/nutrition': ['nutrition', 'FUEL', 'Nutrition'],
  };
  const currentPath = window.location.pathname;
  const clubDetailMatch = currentPath.match(/^\/clubs\/(\d+)$/);
  const clubCalendarMatch = currentPath.match(/^\/clubs\/(\d+)\/calendar$/);
  const clubId = Number((clubDetailMatch || clubCalendarMatch || [])[1]) || null;
  const pageName = clubDetailMatch
    ? 'club-detail'
    : clubCalendarMatch
      ? 'calendar'
      : (pageNames[currentPath] || pageNames['/'])[0];
  const pageMetadata = pageName === 'club-detail'
    ? ['club-detail', 'COMMUNITY', 'Club']
    : pageName === 'calendar' && clubCalendarMatch
      ? ['calendar', 'CLUB UPDATES', 'Club calendar']
      : pageNames[currentPath] || pageNames['/'];
  const [, pageKicker, pageTitle] = pageMetadata;
  const activeNavigationPage = pageName === 'club-detail' ? 'club' : pageName;

  for (const page of homePage.querySelectorAll('[data-app-page]')) {
    page.hidden = page.dataset.appPage !== pageName;
  }
  for (const link of homePage.querySelectorAll('[data-nav-page]')) {
    link.classList.toggle('active', link.dataset.navPage === activeNavigationPage);
  }
  homePage.querySelector('[data-page-kicker]').textContent = pageKicker;
  if (pageName === 'home') {
    homePage.querySelector('[data-page-title]').innerHTML =
      'Good training, <span data-home-name>athlete</span>.';
  } else {
    homePage.querySelector('[data-page-title]').textContent = pageTitle;
  }
  fetch('/api/me')
    .then(async (response) => {
      if (response.status === 401) {
        homePage.querySelector('[data-sidebar-username]').textContent = 'Guest';
        homePage.querySelector('[data-sidebar-auth]').textContent = 'Sign in';
        homePage.querySelector('[data-sidebar-auth]').href = '/student/login';
        if (pageName === 'club') {
          homePage.querySelector('[data-club-page-content]').innerHTML =
            '<p class="empty-state"><a href="/student/login">Sign in</a> to view club membership.</p>';
        }
        if (pageName === 'members') {
          homePage.querySelector('[data-members-page-content]').textContent =
            'Sign in to manage club members.';
        }
        return;
      }
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Could not load your account.');
      const user = data.user;
      const isInstructorMode = user.role === 'instructor';
      homePage.dataset.accountMode = user.role;
      homePage.querySelector('[data-sidebar-username]').textContent = user.username;
      homePage.querySelector('[data-sidebar-auth]').textContent =
        user.role === 'instructor' ? 'Instructor view' : 'Student view';
      homePage.querySelector('[data-sidebar-auth]').href =
        user.role === 'instructor' ? '/instructor/dashboard' : '/student/dashboard';
      for (const link of homePage.querySelectorAll('[data-instructor-nav]')) {
        link.hidden = !isInstructorMode;
      }
      for (const link of homePage.querySelectorAll('[data-student-nav]')) {
        link.hidden = isInstructorMode;
      }
      for (const label of homePage.querySelectorAll('[data-feedback-nav-label]')) {
        label.textContent = isInstructorMode ? 'Student feedback' : 'Personal feedback';
      }
      const studentHome = homePage.querySelector('[data-student-home]');
      if (studentHome) studentHome.hidden = isInstructorMode;
      const instructorHome = homePage.querySelector('[data-instructor-home]');
      if (instructorHome) instructorHome.hidden = !isInstructorMode;
      const modeSwitch = homePage.querySelector('[data-mode-switch]');
      const nextRole = isInstructorMode ? 'student' : 'instructor';
      modeSwitch.hidden = !user.roles.includes(nextRole);
      modeSwitch.textContent = isInstructorMode
        ? 'Switch to Student view'
        : 'Switch to Instructor view';
      modeSwitch.addEventListener('click', async () => {
        modeSwitch.disabled = true;
        try {
          await apiRequest('/api/switch-role', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ role: nextRole }),
          });
          window.location.assign('/');
        } catch (error) {
          homePage.querySelector('[data-home-status]').textContent =
            error.message || 'Could not switch views.';
          modeSwitch.disabled = false;
        }
      });
      const homeName = homePage.querySelector('[data-home-name]');
      if (homeName) homeName.textContent = user.username;
      homePage.querySelector('[data-sign-out-app]').hidden = false;
      const { clubs } = await apiRequest('/api/my-clubs');
      const canViewAnyLessonPlans = clubs.some((club) => club.can_view_plans);
      const studentOnlyPages = [
        'training', 'kumite', 'training-plan', 'nutrition',
      ];
      if (
        (isInstructorMode && studentOnlyPages.includes(pageName))
        || (!isInstructorMode && pageName === 'members')
      ) {
        window.location.replace(isInstructorMode ? '/instructor/dashboard' : '/club');
        return;
      }
      if (pageName === 'home') {
        homePage.querySelector('[data-page-kicker]').textContent =
          isInstructorMode ? 'CLUB WORKSPACE' : 'PERSONAL TRAINING';
        homePage.querySelector('[data-page-title]').textContent =
          isInstructorMode ? `${user.username}'s club` : `Welcome, ${user.username}.`;
        await loadAppHome(homePage, user, clubs);
      }
      if (pageName === 'kata') await loadKataLibrary(homePage);
      if (pageName === 'techniques') await loadTechniqueLibrary(homePage);
      for (const link of homePage.querySelectorAll('[data-lesson-plans-nav]')) {
        link.hidden = !canViewAnyLessonPlans;
      }
      if (pageName === 'lesson-plans' && !canViewAnyLessonPlans) {
        window.location.replace('/club');
        return;
      }
      if (pageName === 'club') await loadAppClub(homePage, clubs);
      if (pageName === 'club-detail') await loadClubDetail(homePage, clubId, clubs);
      if (pageName === 'members') await loadMembersPage(homePage);
      if (pageName === 'calendar') await loadCalendarPage(homePage, clubCalendarMatch ? clubId : null, clubs);
      if (pageName === 'lesson-plans') {
        await loadLessonPlansPage(homePage, clubs, isInstructorMode);
      }
      if (pageName === 'feedback') await loadFeedbackPage(homePage, user);
      if (studentTrackerConfig[pageName]) {
        await loadStudentTrackerPage(homePage, pageName);
      }
    })
    .catch((error) => {
      homePage.querySelector('[data-home-status]').textContent =
        error.message || 'Could not load your account.';
    });

  const signOutButton = homePage.querySelector('[data-sign-out-app]');
  signOutButton.addEventListener('click', async () => {
    signOutButton.disabled = true;
    try {
      await apiRequest('/api/logout', { method: 'POST' });
      window.location.assign('/student/login');
    } catch (error) {
      signOutButton.disabled = false;
      window.alert(error.message || 'The server could not be reached.');
    }
  });

  const agentForm = homePage.querySelector('[data-agent-form]');
  if (agentForm) {
    agentForm.addEventListener('submit', (event) => {
      event.preventDefault();
      const input = agentForm.elements.namedItem('message');
      const message = input.value.trim();
      if (!message) return;
      const messages = homePage.querySelector('[data-agent-messages]');
      const userMessage = document.createElement('p');
      userMessage.className = 'agent-message agent-message-user';
      userMessage.textContent = message;
      messages.append(userMessage);
      input.value = '';

      const lowerMessage = message.toLowerCase();
      let reply =
        'Keep the session controlled: warm up, work on one clear objective, and finish with easy movement and hydration.';
      if (lowerMessage.includes('recovery') || lowerMessage.includes('sore')) {
        reply = 'Recovery check: use light mobility, quality sleep, and a low-intensity session today if soreness is above normal.';
      } else if (lowerMessage.includes('kata')) {
        reply = 'For kata practice, repeat one sequence slowly, check posture and balance, then finish two controlled full runs.';
      } else if (lowerMessage.includes('kumite') || lowerMessage.includes('spar')) {
        reply = 'Build sparring from distance and timing: 3 rounds of controlled entries, exits, and defensive reactions.';
      } else if (lowerMessage.includes('plan') || lowerMessage.includes('week')) {
        reply = 'A balanced week can include two technique days, one conditioning day, one kumite session, and active recovery.';
      }
      const agentMessage = document.createElement('p');
      agentMessage.className = 'agent-message';
      agentMessage.textContent = reply;
      window.setTimeout(() => messages.append(agentMessage), 350);
    });
  }
}

if ('serviceWorker' in navigator && window.isSecureContext) {
  navigator.serviceWorker.register('/service-worker.js').catch((error) => {
    console.error('Could not register the app service worker:', error);
  });
}

if (authForm) {
  const message = authForm.querySelector('.form-message');
  const submitButton = authForm.querySelector('button[type="submit"]');

  authForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const isRegistration = ['/api/students', '/api/instructors'].includes(
      authForm.dataset.endpoint,
    );
    message.textContent = isRegistration ? 'Creating your account...' : 'Signing in...';
    submitButton.disabled = true;
    const formData = new FormData(authForm);
    const payload = Object.fromEntries(formData.entries());
    payload.username = payload.username.trim();

    try {
      await apiRequest(authForm.dataset.endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      window.location.assign(authForm.dataset.redirect);
    } catch (error) {
      message.textContent = error.message || 'The server could not be reached.';
      submitButton.disabled = false;
    }
  });
}

function addClubCard(container, heading, detail) {
  const card = document.createElement('article');
  card.className = 'club-card';
  const title = document.createElement('h3');
  title.textContent = heading;
  const description = document.createElement('p');
  description.textContent = detail;
  card.append(title, description);
  container.append(card);
}

function createTextElement(tagName, className, text) {
  const element = document.createElement(tagName);
  if (className) element.className = className;
  element.textContent = text;
  return element;
}

function renderMembershipControls(
  container, club, owner, members, grades, refreshMembers
) {
  const section = document.createElement('section');
  section.className = 'club-panel';
  section.append(createTextElement('h3', '', 'Club members'));
  const ownerRow = document.createElement('article');
  ownerRow.className = 'club-member-row';
  ownerRow.append(
    createTextElement('strong', '', owner.username),
    createTextElement('p', '', 'Club admin (owner) - cannot be removed'),
  );
  section.append(ownerRow);
  for (const member of members) {
    const card = document.createElement('article');
    card.className = 'club-member-row';
    const identity = document.createElement('div');
    identity.className = 'club-member-identity';
    identity.append(createTextElement('strong', '', member.username));
    identity.append(
      createTextElement('p', '', `Joined ${member.joined_at.slice(0, 10)}`),
    );
    const roleLabel = document.createElement('label');
    roleLabel.append(document.createTextNode('Club role'));
    const roleSelect = document.createElement('select');
    roleSelect.name = 'club_role';
    for (const [value, label] of [
      ['student', 'Student'],
      ['coach', 'Coach'],
      ['instructor', 'Instructor'],
    ]) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = label;
      roleSelect.append(option);
    }
    roleSelect.value = member.club_role;
    roleLabel.append(roleSelect);

    const gradeLabel = document.createElement('label');
    gradeLabel.append(document.createTextNode('Karate grade'));
    const gradeSelect = document.createElement('select');
    gradeSelect.name = 'grade';
    const noGradeOption = document.createElement('option');
    noGradeOption.value = '';
    noGradeOption.textContent = 'Not set';
    gradeSelect.append(noGradeOption);
    if (member.grade && !grades.includes(member.grade)) {
      const legacyGradeOption = document.createElement('option');
      legacyGradeOption.value = member.grade;
      legacyGradeOption.textContent = `${member.grade} (legacy; choose a rank to replace)`;
      legacyGradeOption.disabled = true;
      gradeSelect.append(legacyGradeOption);
    }
    for (const grade of grades) {
      const option = document.createElement('option');
      option.value = grade;
      option.textContent = grade;
      gradeSelect.append(option);
    }
    gradeSelect.value = member.grade || '';
    gradeLabel.append(gradeSelect);

    const fields = document.createElement('div');
    fields.className = 'club-member-fields';
    fields.append(gradeLabel, roleLabel);

    const saveButton = document.createElement('button');
    saveButton.type = 'button';
    saveButton.textContent = 'Save';
    const message = document.createElement('p');
    message.className = 'club-member-message';
    message.setAttribute('role', 'status');
    const actions = document.createElement('div');
    actions.className = 'club-member-actions';
    const removeButton = document.createElement('button');
    removeButton.type = 'button';
    removeButton.textContent = 'Remove from club';
    actions.append(saveButton, removeButton, message);
    saveButton.addEventListener('click', async () => {
      saveButton.disabled = true;
      message.textContent = 'Saving...';
      try {
        const data = await apiRequest(`/api/clubs/${club.id}/members/${member.id}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            club_role: roleSelect.value,
            grade: gradeSelect.value,
          }),
        });
        member.club_role = data.member.club_role;
        member.grade = data.member.grade;
        message.textContent = 'Member details saved.';
      } catch (error) {
        message.textContent = error.message || 'Could not save member access.';
      } finally {
        saveButton.disabled = false;
      }
    });
    removeButton.addEventListener('click', async () => {
      if (!window.confirm(
        `Remove ${member.username} from ${club.name}? Their club-specific records and uploaded plans will be deleted.`,
      )) return;
      removeButton.disabled = true;
      message.textContent = 'Removing member and club data...';
      try {
        await apiRequest(`/api/clubs/${club.id}/members/${member.id}`, {
          method: 'DELETE',
        });
        message.textContent = 'Member removed; their club data was deleted.';
        await refreshMembers();
      } catch (error) {
        message.textContent = error.message || 'Could not remove this member.';
        removeButton.disabled = false;
      }
    });
    card.append(identity, fields, actions);
    section.append(card);
  }
  if (!members.length) {
    section.append(createTextElement('p', 'empty-state', 'No members have joined yet.'));
  }
  container.append(section);
}

function renderOwnershipTransfer(container, club, owner, members) {
  const section = document.createElement('section');
  section.className = 'club-panel';
  section.append(createTextElement('h3', '', 'Transfer club ownership'));
  section.append(
    createTextElement(
      'p',
      '',
      `Current admin: ${owner.username}. Enter your password again to confirm the transfer.`,
    ),
  );
  if (!members.length) {
    section.append(
      createTextElement(
        'p',
        'empty-state',
        'A club must have a member before ownership can be transferred.',
      ),
    );
    container.append(section);
    return;
  }

  const form = document.createElement('form');
  form.className = 'tracker-form';
  const grid = document.createElement('div');
  grid.className = 'tracker-form-grid';
  const memberLabel = document.createElement('label');
  memberLabel.className = 'tracker-field';
  memberLabel.append(document.createTextNode('New club admin'));
  const memberSelect = document.createElement('select');
  memberSelect.name = 'new_owner_id';
  memberSelect.required = true;
  for (const member of members) {
    const option = document.createElement('option');
    option.value = member.id;
    option.textContent = member.username;
    memberSelect.append(option);
  }
  memberLabel.append(memberSelect);

  const passwordLabel = document.createElement('label');
  passwordLabel.className = 'tracker-field';
  passwordLabel.append(document.createTextNode('Your password'));
  const passwordInput = document.createElement('input');
  passwordInput.type = 'password';
  passwordInput.name = 'password';
  passwordInput.required = true;
  passwordInput.minLength = 8;
  passwordInput.maxLength = 128;
  passwordInput.autocomplete = 'current-password';
  passwordLabel.append(passwordInput);
  grid.append(memberLabel, passwordLabel);

  const message = createTextElement('p', 'form-message', '');
  message.setAttribute('role', 'status');
  const submit = createTextElement('button', '', 'Transfer ownership');
  submit.type = 'submit';
  form.append(grid, message, submit);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    submit.disabled = true;
    message.textContent = 'Transferring ownership...';
    try {
      const result = await apiRequest(`/api/clubs/${club.id}/transfer`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          new_owner_id: Number(memberSelect.value),
          password: passwordInput.value,
        }),
      });
      message.textContent =
        `Ownership transferred to ${result.transfer.owner_username}. Returning to your dashboard...`;
      window.setTimeout(() => window.location.assign('/instructor/dashboard'), 900);
    } catch (error) {
      message.textContent = error.message || 'Could not transfer club ownership.';
      submit.disabled = false;
    }
  });
  section.append(form);
  container.append(section);
}

async function loadMembersPage(homePage) {
  const container = homePage.querySelector('[data-members-page-content]');
  let managedClub = null;

  async function refreshMembers() {
    const data = await apiRequest(`/api/clubs/${managedClub.id}/members`);
    container.replaceChildren();
    renderMembershipControls(
      container,
      managedClub,
      data.owner,
      data.members,
      data.grades,
      refreshMembers,
    );
    renderOwnershipTransfer(container, managedClub, data.owner, data.members);
  }

  try {
    const { clubs } = await apiRequest('/api/my-clubs');
    managedClub = clubs.find((club) => club.club_role === 'instructor');
    if (!managedClub) {
      container.replaceChildren(
        createTextElement(
          'p',
          'empty-state',
          'You do not manage a club with this account.',
        ),
      );
      return;
    }
    await refreshMembers();
  } catch (error) {
    container.replaceChildren(
      createTextElement(
        'p',
        'form-message',
        error.message || 'Could not load club members.',
      ),
    );
  }
}

async function loadAppClub(homePage, clubs) {
  const container = homePage.querySelector('[data-club-page-content]');
  const message = homePage.querySelector('[data-club-page-message]');
  container.replaceChildren();
  message.textContent = '';
  if (!clubs.length) {
    container.append(
      createTextElement('p', 'empty-state', 'You have not joined or created a club yet.'),
    );
    return;
  }
  for (const club of clubs) {
    const card = document.createElement('article');
    card.className = 'club-card';
    const title = createTextElement('h3', '', '');
    const clubLink = createTextElement('a', '', club.name);
    clubLink.href = `/clubs/${club.id}`;
    title.append(clubLink);
    card.append(title);
    card.append(
      createTextElement(
        'p',
        '',
        `Instructor: ${club.instructor_username} · Your role: ${club.club_role}`,
      ),
    );
    if (club.invite_code) {
      card.append(createTextElement('p', '', `Invite code: ${club.invite_code}`));
    }
    const links = document.createElement('p');
    const clubLinks = [
      ['Open club', `/clubs/${club.id}`],
      ['Club calendar', `/clubs/${club.id}/calendar`],
    ];
    if (club.can_view_plans) {
      clubLinks.push(['Lesson plans', `/lesson-plans?club_id=${club.id}`]);
    }
    if (club.club_role === 'instructor') {
      clubLinks.push(['Members', '/members']);
    }
    clubLinks.forEach(([label, href], index) => {
      if (index) links.append(document.createTextNode(' · '));
      const link = createTextElement('a', '', label);
      link.href = href;
      links.append(link);
    });
    card.append(links);
    if (homePage.dataset.accountMode === 'student') {
      appendLeaveClubButton(card, club);
    }
    container.append(card);
  }
}

function appendLeaveClubButton(container, club) {
  if (club.is_owner) return;
  const button = createTextElement('button', '', 'Leave club');
  button.type = 'button';
  const message = createTextElement('p', 'form-message', '');
  button.addEventListener('click', async () => {
    if (!window.confirm(
      `Leave ${club.name}? Your club-specific feedback and contributions will be deleted.`,
    )) return;
    button.disabled = true;
    message.textContent = 'Leaving club...';
    try {
      await apiRequest(`/api/student/clubs/${club.id}`, { method: 'DELETE' });
      window.location.assign('/club');
    } catch (error) {
      message.textContent = error.message || 'Could not leave this club.';
      button.disabled = false;
    }
  });
  container.append(button, message);
}

async function loadClubDetail(homePage, clubId, clubs) {
  const container = homePage.querySelector('[data-club-detail-content]');
  const message = homePage.querySelector('[data-club-detail-message]');
  const heading = homePage.querySelector('[data-club-detail-name]');
  const club = clubs.find((item) => item.id === clubId);
  container.replaceChildren();
  if (!club) {
    heading.textContent = 'Club';
    message.textContent = 'This club is not available to your account.';
    return;
  }

  heading.textContent = club.name;
  homePage.querySelector('[data-page-title]').textContent = club.name;
  message.textContent = '';
  const details = [
    createTextElement('p', '', `Instructor: ${club.instructor_username}`),
    createTextElement('p', '', `Your role: ${club.club_role}`),
  ];
  if (club.club_role !== 'instructor') {
    details.push(
      createTextElement('p', '', `Your rank: ${club.grade || 'Not set'}`),
    );
  }
  container.append(...details);
  if (club.invite_code) {
    container.append(createTextElement('p', '', `Invite code: ${club.invite_code}`));
  }

  const links = document.createElement('p');
  const clubLinks = [
    ["Open this club's calendar", `/clubs/${club.id}/calendar`],
  ];
  if (club.can_view_plans) {
    clubLinks.push(['Lesson plans', `/lesson-plans?club_id=${club.id}`]);
  }
  if (club.club_role === 'instructor') {
    clubLinks.push(['Manage members', '/members']);
  }
  clubLinks.forEach(([label, href], index) => {
    if (index) links.append(document.createTextNode(' · '));
    const link = createTextElement('a', '', label);
    link.href = href;
    links.append(link);
  });
  container.append(links);
  const backLink = createTextElement('a', '', 'All clubs');
  backLink.href = '/club';
  container.append(backLink);
  if (homePage.dataset.accountMode === 'student') {
    appendLeaveClubButton(container, club);
  }
}

async function loadCalendarPage(homePage, scopedClubId, clubs) {
  const container = homePage.querySelector('[data-calendar-content]');
  const filters = homePage.querySelector('[data-calendar-filters]');
  const monthLabel = homePage.querySelector('[data-calendar-month]');
  const previousButton = homePage.querySelector('[data-calendar-previous]');
  const nextButton = homePage.querySelector('[data-calendar-next]');
  const calendarDescription = homePage.querySelector('[data-calendar-description]');
  const clubPageLink = homePage.querySelector('[data-calendar-club-link]');
  const addButton = homePage.querySelector('[data-calendar-add-event]');
  const form = homePage.querySelector('[data-calendar-event-form]');
  const formDialog = homePage.querySelector('[data-calendar-form-dialog]');
  const eventDialog = homePage.querySelector('[data-calendar-event-dialog]');
  const formHeading = homePage.querySelector('[data-calendar-form-heading]');
  const formMessage = homePage.querySelector('[data-calendar-form-message]');
  const saveButton = homePage.querySelector('[data-calendar-save]');
  const eventScopeLabel = homePage.querySelector('[data-calendar-event-scope-label]');
  const eventScopeSelect = homePage.querySelector('[data-calendar-event-scope]');
  const eventClubLabel = homePage.querySelector('[data-calendar-event-club-label]');
  const eventClubSelect = homePage.querySelector('[data-calendar-event-club]');
  const eventTitle = homePage.querySelector('[data-calendar-event-title]');
  const eventTypeLabel = homePage.querySelector('[data-calendar-event-type]');
  const eventTime = homePage.querySelector('[data-calendar-event-time]');
  const eventLocation = homePage.querySelector('[data-calendar-event-location]');
  const eventDescription = homePage.querySelector('[data-calendar-event-description]');
  const eventMessage = homePage.querySelector('[data-calendar-event-message]');
  const editEventButton = homePage.querySelector('[data-calendar-edit-event]');
  const deleteEventButton = homePage.querySelector('[data-calendar-delete-event]');
  const scopedClub = scopedClubId
    ? clubs.find((club) => club.id === scopedClubId)
    : null;
  if (scopedClubId && !scopedClub) {
    addButton.hidden = true;
    container.replaceChildren(
      createTextElement('p', 'form-message', 'This club is not available to your account.'),
    );
    return;
  }
  const state = {
    clubs: scopedClub ? [scopedClub] : clubs,
    manageableClubs: (scopedClub ? [scopedClub] : clubs).filter(
      (club) => club.club_role === 'instructor',
    ),
    scopedClubId: scopedClub ? scopedClub.id : null,
    visibleClubIds: new Set((scopedClub ? [scopedClub] : clubs).map((club) => club.id)),
    includePersonal: !scopedClub,
    currentMonth: new Date(new Date().getFullYear(), new Date().getMonth(), 1),
    events: [],
    selectedEvent: null,
    editingEvent: null,
  };

  function canManageClubEvents(clubId) {
    const club = state.clubs.find(
      (item) => item.id === (clubId || state.scopedClubId),
    );
    return Boolean(club && club.club_role === 'instructor');
  }

  function selectedTargetClubId() {
    if (state.editingEvent && state.editingEvent.event_type === 'club') {
      return state.editingEvent.club_id;
    }
    if (state.scopedClubId) return state.scopedClubId;
    return Number(eventClubSelect.value) || null;
  }

  function dateKey(date) {
    return [
      date.getFullYear(),
      String(date.getMonth() + 1).padStart(2, '0'),
      String(date.getDate()).padStart(2, '0'),
    ].join('-');
  }

  function eventDateRangeContains(event, day) {
    return event.starts_at.slice(0, 10) <= day && day <= event.ends_at.slice(0, 10);
  }

  function openEventForm(eventToEdit, selectedDate) {
    form.reset();
    state.editingEvent = eventToEdit || null;
    form.elements.namedItem('event_id').value = eventToEdit ? eventToEdit.id : '';
    eventScopeLabel.hidden =
      Boolean(state.scopedClubId || !state.manageableClubs.length || eventToEdit);
    eventScopeSelect.disabled = Boolean(state.scopedClubId || eventToEdit);
    eventScopeSelect.value = eventToEdit
      ? eventToEdit.event_type
      : state.scopedClubId
        ? 'club'
        : 'personal';
    eventClubSelect.value = String(
      eventToEdit && eventToEdit.event_type === 'club'
        ? eventToEdit.club_id
        : state.scopedClubId || state.manageableClubs[0]?.id || '',
    );
    eventClubLabel.hidden =
      Boolean(state.scopedClubId || eventToEdit)
      || eventScopeSelect.value !== 'club'
      || state.manageableClubs.length < 2;
    if (eventToEdit) {
      form.elements.namedItem('title').value = eventToEdit.title;
      form.elements.namedItem('starts_at').value = eventToEdit.starts_at.slice(0, 16);
      form.elements.namedItem('ends_at').value = eventToEdit.ends_at.slice(0, 16);
      form.elements.namedItem('location').value = eventToEdit.location;
      form.elements.namedItem('description').value = eventToEdit.description;
      formHeading.textContent = 'Edit event';
      saveButton.textContent = 'Save changes';
    } else {
      const startDate = selectedDate || dateKey(new Date());
      form.elements.namedItem('starts_at').value = `${startDate}T18:00`;
      form.elements.namedItem('ends_at').value = `${startDate}T19:00`;
      formHeading.textContent = 'Add event';
      saveButton.textContent = 'Save event';
    }
    formMessage.textContent = '';
    formDialog.showModal();
    form.elements.namedItem('title').focus();
  }

  function showEventDetails(calendarEvent, canManage) {
    state.selectedEvent = calendarEvent;
    eventTitle.textContent = calendarEvent.title;
    eventTypeLabel.textContent =
      calendarEvent.event_type === 'personal' ? 'Private personal event' : 'Club event';
    eventTime.textContent =
      `${calendarEvent.starts_at.replace('T', ' ')} – ${calendarEvent.ends_at.replace('T', ' ')}`;
    eventLocation.textContent = calendarEvent.location || '';
    eventLocation.hidden = !calendarEvent.location;
    eventDescription.textContent = calendarEvent.description || '';
    eventDescription.hidden = !calendarEvent.description;
    eventMessage.textContent = '';
    editEventButton.hidden = !canManage;
    deleteEventButton.hidden = !canManage;
    eventDialog.showModal();
  }

  function renderMonth() {
    container.replaceChildren();

    const year = state.currentMonth.getFullYear();
    const month = state.currentMonth.getMonth();
    monthLabel.textContent = state.currentMonth.toLocaleDateString(undefined, {
      month: 'long',
      year: 'numeric',
    });
    addButton.hidden = Boolean(
      state.scopedClubId && !canManageClubEvents(state.scopedClubId),
    );

    const grid = document.createElement('div');
    grid.className = 'calendar-grid';
    for (const dayName of ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']) {
      grid.append(createTextElement('div', 'calendar-weekday', dayName));
    }

    const firstWeekday = new Date(year, month, 1).getDay();
    const firstVisibleDate = new Date(year, month, 1 - firstWeekday);
    for (let index = 0; index < 42; index += 1) {
      const cellDate = new Date(
        firstVisibleDate.getFullYear(),
        firstVisibleDate.getMonth(),
        firstVisibleDate.getDate() + index,
      );
      const cell = document.createElement('div');
      cell.className = 'calendar-day';
      if (cellDate.getMonth() !== month) cell.classList.add('calendar-day-outside');
      const dayKey = dateKey(cellDate);
      if (dayKey === dateKey(new Date())) cell.classList.add('calendar-day-today');
      const dayButton = createTextElement(
        'button',
        'calendar-date-button',
        String(cellDate.getDate()),
      );
      dayButton.type = 'button';
      dayButton.setAttribute('aria-label', `Add event on ${dayKey}`);
      dayButton.disabled = Boolean(
        state.scopedClubId && !canManageClubEvents(state.scopedClubId),
      );
      dayButton.addEventListener('click', () => {
        state.currentMonth = new Date(cellDate.getFullYear(), cellDate.getMonth(), 1);
        renderMonth();
        openEventForm(null, dayKey);
      });
      cell.append(dayButton);
      const dayEvents = state.events.filter((event) => {
        const visible = event.event_type === 'personal'
          ? state.includePersonal
          : state.visibleClubIds.has(event.club_id);
        return visible && eventDateRangeContains(event, dayKey);
      });
      if (dayEvents.length) cell.classList.add('calendar-day-has-event');
      for (const calendarEvent of dayEvents) {
        const eventButton = document.createElement('button');
        eventButton.type = 'button';
        eventButton.className = 'calendar-event calendar-event-button';
        const eventStartDate = calendarEvent.starts_at.slice(0, 10);
        const eventEndDate = calendarEvent.ends_at.slice(0, 10);
        const label =
          dayKey === eventStartDate
            ? calendarEvent.title
            : `Continues: ${calendarEvent.title}`;
        if (calendarEvent.event_type === 'personal') {
          eventButton.classList.add('calendar-event-personal');
        }
        eventButton.append(createTextElement('strong', '', label));
        let timeLabel = 'All day';
        if (dayKey === eventStartDate && dayKey === eventEndDate) {
          timeLabel =
            `${calendarEvent.starts_at.slice(11, 16)}–${calendarEvent.ends_at.slice(11, 16)}`;
        } else if (dayKey === eventStartDate) {
          timeLabel = calendarEvent.starts_at.slice(11, 16);
        } else if (dayKey === eventEndDate) {
          timeLabel = `Until ${calendarEvent.ends_at.slice(11, 16)}`;
        }
        const eventType =
          calendarEvent.event_type === 'personal' ? 'Personal · ' : '';
        eventButton.append(createTextElement('small', '', `${eventType}${timeLabel}`));
        const canManage =
          calendarEvent.event_type === 'personal'
          || canManageClubEvents(calendarEvent.club_id);
        eventButton.addEventListener('click', () =>
          showEventDetails(calendarEvent, canManage),
        );
        cell.append(eventButton);
      }
      grid.append(cell);
    }
    container.append(grid);
  }

  function addCalendarFilter(labelText, checked, onChange) {
    const label = document.createElement('label');
    label.className = 'calendar-filter';
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.checked = checked;
    checkbox.addEventListener('change', () => onChange(checkbox.checked));
    label.append(checkbox, document.createTextNode(labelText));
    filters.append(label);
  }

  function renderCalendarFilters() {
    filters.replaceChildren();
    filters.hidden = Boolean(state.scopedClubId);
    if (state.scopedClubId) return;
    addCalendarFilter('Personal events', state.includePersonal, (checked) => {
      state.includePersonal = checked;
      renderMonth();
    });
    for (const club of state.clubs) {
      addCalendarFilter(club.name, state.visibleClubIds.has(club.id), (checked) => {
        if (checked) {
          state.visibleClubIds.add(club.id);
        } else {
          state.visibleClubIds.delete(club.id);
        }
        renderMonth();
      });
    }
  }

  async function loadEvents() {
    const errors = [];
    async function loadEventType(path, label, eventType, clubId) {
      try {
        const result = await apiRequest(path);
        if (!Array.isArray(result.events)) {
          throw new Error(`The ${label.toLowerCase()} events response was invalid.`);
        }
        return result.events.map((event) => ({
          ...event,
          event_type: eventType,
          ...(clubId ? { club_id: clubId } : {}),
        }));
      } catch (error) {
        errors.push(`${label}: ${error.message || 'Could not load events.'}`);
        return [];
      }
    }

    const requests = [];
    if (!state.scopedClubId) {
      requests.push(
        loadEventType('/api/personal-events', 'Personal events', 'personal'),
      );
    }
    for (const club of state.clubs) {
      requests.push(
        loadEventType(
          `/api/clubs/${club.id}/events`,
          `${club.name} events`,
          'club',
          club.id,
        ),
      );
    }
    const eventGroups = await Promise.all(requests);
    state.events = [].concat(...eventGroups);
    renderMonth();
    if (errors.length) {
      container.prepend(createTextElement('p', 'form-message', errors.join(' ')));
    }
  }

  function resetEventForm() {
    form.reset();
    state.editingEvent = null;
    form.elements.namedItem('event_id').value = '';
    formHeading.textContent = 'Add event';
    saveButton.textContent = 'Save event';
    formMessage.textContent = '';
    eventScopeSelect.disabled = Boolean(state.scopedClubId);
    eventScopeSelect.value = state.scopedClubId ? 'club' : 'personal';
    eventScopeLabel.hidden =
      Boolean(state.scopedClubId || !state.manageableClubs.length);
    eventClubLabel.hidden =
      Boolean(state.scopedClubId)
      || eventScopeSelect.value !== 'club'
      || state.manageableClubs.length < 2;
  }

  eventScopeSelect.addEventListener('change', () => {
    eventClubLabel.hidden =
      Boolean(state.scopedClubId || state.editingEvent)
      || eventScopeSelect.value !== 'club'
      || state.manageableClubs.length < 2;
  });
  previousButton.addEventListener('click', () => {
    state.currentMonth = new Date(
      state.currentMonth.getFullYear(),
      state.currentMonth.getMonth() - 1,
      1,
    );
    renderMonth();
  });
  nextButton.addEventListener('click', () => {
    state.currentMonth = new Date(
      state.currentMonth.getFullYear(),
      state.currentMonth.getMonth() + 1,
      1,
    );
    renderMonth();
  });
  addButton.addEventListener('click', () => {
    openEventForm(null);
  });
  homePage.querySelector('[data-calendar-cancel]').addEventListener('click', () => {
    formDialog.close();
  });
  homePage.querySelector('[data-calendar-close-event]').addEventListener('click', () => {
    eventDialog.close();
  });
  editEventButton.addEventListener('click', () => {
    const eventToEdit = state.selectedEvent;
    eventDialog.close();
    if (eventToEdit) openEventForm(eventToEdit);
  });
  deleteEventButton.addEventListener('click', async () => {
    const calendarEvent = state.selectedEvent;
    if (!calendarEvent || !window.confirm(`Delete "${calendarEvent.title}"?`)) return;
    deleteEventButton.disabled = true;
    eventMessage.textContent = 'Deleting event...';
    try {
      const eventPath =
        calendarEvent.event_type === 'personal'
          ? `/api/personal-events/${calendarEvent.id}`
          : `/api/clubs/${calendarEvent.club_id}/events/${calendarEvent.id}`;
      await apiRequest(eventPath, { method: 'DELETE' });
      eventDialog.close();
      await loadEvents();
    } catch (error) {
      eventMessage.textContent = error.message || 'Could not delete the event.';
    } finally {
      deleteEventButton.disabled = false;
    }
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const eventType = state.scopedClubId
      ? 'club'
      : state.editingEvent
        ? state.editingEvent.event_type
        : eventScopeSelect.value;
    const targetClubId = eventType === 'club' ? selectedTargetClubId() : null;
    if (eventType === 'club' && !canManageClubEvents(targetClubId)) {
      formMessage.textContent = "Only this club's instructors can add club events.";
      return;
    }
    const formData = new FormData(form);
    const eventId = formData.get('event_id');
    const payload = Object.fromEntries(formData.entries());
    delete payload.event_id;
    delete payload.event_scope;
    saveButton.disabled = true;
    formMessage.textContent = 'Saving event...';
    try {
      const eventPath =
        eventType === 'personal'
          ? '/api/personal-events'
          : `/api/clubs/${targetClubId}/events`;
      await apiRequest(
        `${eventPath}${eventId ? `/${eventId}` : ''}`,
        {
          method: eventId ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        },
      );
      formDialog.close();
      await loadEvents();
    } catch (error) {
      formMessage.textContent = error.message || 'Could not save the event.';
    } finally {
      saveButton.disabled = false;
    }
  });

  try {
    eventClubSelect.replaceChildren();
    for (const club of state.manageableClubs) {
      const option = document.createElement('option');
      option.value = club.id;
      option.textContent = club.name;
      eventClubSelect.append(option);
    }
    if (scopedClub) {
      homePage.querySelector('[data-page-title]').textContent =
        `${scopedClub.name} calendar`;
      calendarDescription.textContent = `Events for ${scopedClub.name}.`;
      clubPageLink.href = `/clubs/${scopedClub.id}`;
      clubPageLink.hidden = false;
    }
    renderCalendarFilters();
    await loadEvents();
  } catch (error) {
    container.replaceChildren(
      createTextElement('p', 'form-message', error.message || 'Could not load calendar events.'),
    );
  }
}

function createLessonPlanForm(club, onSaved) {
  const form = document.createElement('form');
  form.className = 'club-panel';
  form.enctype = 'multipart/form-data';
  form.append(createTextElement('h3', '', 'Upload a lesson plan'));
  for (const [name, labelText] of [
    ['title', 'Plan title'],
    ['description', 'Details'],
  ]) {
    const label = document.createElement('label');
    label.append(document.createTextNode(labelText));
    const input = name === 'description'
      ? document.createElement('textarea')
      : document.createElement('input');
    input.name = name;
    input.maxLength = 2000;
    input.required = name === 'title';
    label.append(input);
    form.append(label);
  }
  const fileLabel = document.createElement('label');
  fileLabel.append(document.createTextNode('PDF, DOCX, or PPTX file (10 MB maximum)'));
  const fileInput = document.createElement('input');
  fileInput.type = 'file';
  fileInput.name = 'file';
  fileInput.accept = '.pdf,.docx,.pptx';
  fileInput.required = true;
  fileLabel.append(fileInput);
  form.append(fileLabel);
  const message = createTextElement('p', 'form-message', '');
  message.setAttribute('role', 'status');
  const button = document.createElement('button');
  button.type = 'submit';
  button.textContent = 'Upload plan';
  form.append(message, button);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    button.disabled = true;
    message.textContent = 'Uploading lesson plan...';
    try {
      const response = await fetch(`/api/clubs/${club.id}/lesson-plans`, {
        method: 'POST',
        body: new FormData(form),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Could not upload the lesson plan.');
      message.textContent = 'Lesson plan uploaded.';
      form.reset();
      await onSaved();
    } catch (error) {
      message.textContent = error.message || 'Could not upload the lesson plan.';
    } finally {
      button.disabled = false;
    }
  });
  return form;
}

async function loadLessonPlansPage(homePage, clubs, canUpload) {
  const container = homePage.querySelector('[data-lesson-plans-content]');
  container.replaceChildren();
  try {
    if (!clubs.length) {
      container.append(createTextElement('p', 'empty-state', 'Join a club to access its plans.'));
      return;
    }
    const selectedClubId = new URLSearchParams(window.location.search).get('club_id');
    let accessibleClubs = clubs.filter((club) => club.can_view_plans);
    if (selectedClubId) {
      accessibleClubs = accessibleClubs.filter(
        (club) => club.id === Number(selectedClubId),
      );
      if (!accessibleClubs.length) {
        container.append(
          createTextElement('p', 'form-message', 'You do not have lesson-plan access for this club.'),
        );
        return;
      }
    }
    for (const club of accessibleClubs) {
      const section = document.createElement('section');
      section.className = 'club-panel';
      section.append(createTextElement('h3', '', club.name));
      if (canUpload && club.club_role === 'instructor') {
        section.append(
          createLessonPlanForm(
            club,
            () => loadLessonPlansPage(homePage, clubs, canUpload),
          ),
        );
      }
      try {
        const data = await apiRequest(`/api/clubs/${club.id}/lesson-plans`);
        if (!data.plans.length) {
          section.append(createTextElement('p', 'empty-state', 'No lesson plans have been uploaded.'));
        }
        for (const plan of data.plans) {
          const item = document.createElement('article');
          item.className = 'club-card';
          item.append(createTextElement('h4', '', plan.title));
          if (plan.description) item.append(createTextElement('p', '', plan.description));
          const download = createTextElement('a', '', `Download ${plan.original_filename}`);
          download.href = `/api/lesson-plans/${plan.id}/download`;
          item.append(download);
          section.append(item);
        }
      } catch (error) {
        section.append(
          createTextElement('p', 'form-message', error.message || 'Could not load lesson plans.'),
        );
      }
      container.append(section);
    }
  } catch (error) {
    container.append(
      createTextElement('p', 'form-message', error.message || 'Could not load lesson plans.'),
    );
  }
}

const studentTrackerConfig = {
  training: {
    endpoint: '/api/student/trackers/training',
    valueLabel: 'minutes',
    fields: [
      { name: 'entry_date', label: 'Date', type: 'date', required: true },
      { name: 'title', label: 'Session', type: 'text', required: true },
      {
        name: 'tag',
        label: 'Training type',
        type: 'select',
        options: [
          ['karate', 'Karate'],
          ['strength', 'Strength'],
          ['conditioning', 'Conditioning'],
          ['mobility', 'Mobility'],
          ['other', 'Other'],
        ],
      },
      {
        name: 'value',
        label: 'Duration (minutes)',
        type: 'number',
        min: 1,
        max: 720,
        required: true,
      },
      { name: 'details', label: 'Notes', type: 'textarea' },
    ],
  },
  kumite: {
    endpoint: '/api/student/trackers/kumite',
    valueLabel: 'rounds',
    fields: [
      { name: 'entry_date', label: 'Date', type: 'date', required: true },
      { name: 'title', label: 'Practice session', type: 'text', required: true },
      {
        name: 'tag',
        label: 'Focus',
        type: 'select',
        options: [
          ['distance', 'Distance'],
          ['timing', 'Timing'],
          ['defense', 'Defense'],
          ['combinations', 'Combinations'],
          ['other', 'Other'],
        ],
      },
      {
        name: 'value',
        label: 'Rounds',
        type: 'number',
        min: 1,
        max: 100,
        required: true,
      },
      { name: 'details', label: 'Notes', type: 'textarea' },
    ],
  },
  'training-plan': {
    endpoint: '/api/student/trackers/training-plan',
    valueLabel: '',
    fields: [
      { name: 'entry_date', label: 'Week starting', type: 'date', required: true },
      { name: 'title', label: 'Plan name', type: 'text', required: true },
      {
        name: 'tag',
        label: 'Main goal',
        type: 'select',
        options: [
          ['technique', 'Technique'],
          ['conditioning', 'Conditioning'],
          ['kata', 'Kata'],
          ['kumite', 'Kumite'],
          ['flexibility', 'Flexibility'],
          ['other', 'Other'],
        ],
      },
      { name: 'details', label: 'Weekly schedule and notes', type: 'textarea' },
    ],
  },
};

async function loadAppHome(homePage, user, clubs) {
  if (user.role === 'instructor') {
    const summary = homePage.querySelector('[data-instructor-home-summary]');
    if (!clubs.length) {
      summary.textContent =
        'You have not created a club yet. Set one up from your instructor dashboard.';
      return;
    }
    const data = await apiRequest('/api/instructor/club');
    summary.textContent =
      `${data.club.name} · ${data.club.members.length} members. ` +
      'Use this workspace to manage your club, calendar, lesson plans, and student feedback.';
    return;
  }

  const summary = homePage.querySelector('[data-personal-home-summary]');
  const categories = Object.keys(studentTrackerConfig);
  const results = await Promise.all(
    categories.map((category) =>
      apiRequest(studentTrackerConfig[category].endpoint),
    ),
  );
  const labels = {
    training: 'training sessions',
    kumite: 'kumite logs',
    'training-plan': 'training plans',
  };
  summary.textContent = results
    .map((result, index) => `${result.entries.length} ${labels[categories[index]]}`)
    .join(' · ');
}

function createTrackerField(field) {
  const label = document.createElement('label');
  label.className = 'tracker-field';
  label.append(document.createTextNode(field.label));
  let input;
  if (field.type === 'textarea') {
    input = document.createElement('textarea');
  } else if (field.type === 'select') {
    input = document.createElement('select');
    for (const [value, text] of field.options) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = text;
      input.append(option);
    }
  } else {
    input = document.createElement('input');
    input.type = field.type;
  }
  input.name = field.name;
  input.required = Boolean(field.required);
  if (field.min !== undefined) input.min = field.min;
  if (field.max !== undefined) input.max = field.max;
  if (field.name === 'title') input.maxLength = 120;
  if (field.name === 'details') input.maxLength = 2000;
  label.append(input);
  return { label, input };
}

function renderTrackerEntries(container, entries, config, reload, form) {
  container.replaceChildren();
  if (!entries.length) {
    container.append(createTextElement('p', 'empty-state', 'No entries yet.'));
    return;
  }
  for (const entry of entries) {
    const card = document.createElement('article');
    card.className = 'tracker-entry';
    card.append(createTextElement('h3', '', entry.title));
    const value = config.valueLabel && entry.value
      ? ` · ${entry.value} ${config.valueLabel}`
      : '';
    card.append(
      createTextElement(
        'p',
        'tracker-meta',
        `${entry.entry_date} · ${entry.tag}${value}`,
      ),
    );
    if (entry.details) {
      card.append(createTextElement('p', 'tracker-detail', entry.details));
    }
    const actions = document.createElement('div');
    actions.className = 'tracker-actions';
    const edit = createTextElement('button', 'secondary-button', 'Edit');
    edit.type = 'button';
    edit.addEventListener('click', () => {
      form.dataset.entryId = entry.id;
      for (const field of config.fields) {
        form.elements.namedItem(field.name).value = entry[field.name] ?? '';
      }
      form.querySelector('[data-tracker-save]').textContent = 'Save changes';
      form.querySelector('[data-tracker-cancel]').hidden = false;
      form.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    const remove = createTextElement('button', 'secondary-button', 'Delete');
    remove.type = 'button';
    remove.addEventListener('click', async () => {
      if (!window.confirm(`Delete "${entry.title}"?`)) return;
      remove.disabled = true;
      try {
        await apiRequest(`${config.endpoint}/${entry.id}`, { method: 'DELETE' });
        await reload();
      } catch (error) {
        window.alert(error.message || 'Could not delete this entry.');
        remove.disabled = false;
      }
    });
    actions.append(edit, remove);
    card.append(actions);
    container.append(card);
  }
}

async function loadStudentTrackerPage(homePage, pageName) {
  const category = pageName === 'training-plan' ? 'training-plan' : pageName;
  const config = studentTrackerConfig[category];
  const container = homePage.querySelector(
    `[data-tracker-content="${category}"]`,
  );
  container.replaceChildren();
  const form = document.createElement('form');
  form.className = 'tracker-form';
  const fieldGrid = document.createElement('div');
  fieldGrid.className = 'tracker-form-grid';
  for (const field of config.fields) {
    const { label, input } = createTrackerField(field);
    fieldGrid.append(label);
    if (field.name === 'entry_date') {
      const today = new Date();
      input.value = [
        today.getFullYear(),
        String(today.getMonth() + 1).padStart(2, '0'),
        String(today.getDate()).padStart(2, '0'),
      ].join('-');
    }
  }
  const message = createTextElement('p', 'form-message', '');
  message.setAttribute('role', 'status');
  const actions = document.createElement('div');
  actions.className = 'tracker-actions';
  const save = createTextElement('button', '', 'Save entry');
  save.type = 'submit';
  save.dataset.trackerSave = '';
  const cancel = createTextElement('button', 'secondary-button', 'Cancel edit');
  cancel.type = 'button';
  cancel.dataset.trackerCancel = '';
  cancel.hidden = true;
  actions.append(save, cancel);
  form.append(fieldGrid, message, actions);

  const entriesContainer = document.createElement('div');
  entriesContainer.className = 'tracker-list';
  container.append(form, createTextElement('h3', '', 'Your entries'), entriesContainer);

  async function reload() {
    const data = await apiRequest(config.endpoint);
    renderTrackerEntries(entriesContainer, data.entries, config, reload, form);
  }

  function resetForm() {
    form.reset();
    form.dataset.entryId = '';
    const dateInput = form.elements.namedItem('entry_date');
    const today = new Date();
    dateInput.value = [
      today.getFullYear(),
      String(today.getMonth() + 1).padStart(2, '0'),
      String(today.getDate()).padStart(2, '0'),
    ].join('-');
    save.textContent = 'Save entry';
    cancel.hidden = true;
    message.textContent = '';
  }

  cancel.addEventListener('click', resetForm);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const formData = new FormData(form);
    const payload = Object.fromEntries(formData.entries());
    payload.value = Number(payload.value || 0);
    const entryId = form.dataset.entryId;
    save.disabled = true;
    message.textContent = entryId ? 'Saving changes...' : 'Saving entry...';
    try {
      await apiRequest(
        `${config.endpoint}${entryId ? `/${entryId}` : ''}`,
        {
          method: entryId ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        },
      );
      resetForm();
      await reload();
    } catch (error) {
      message.textContent = error.message || 'Could not save this entry.';
    } finally {
      save.disabled = false;
    }
  });

  try {
    await reload();
  } catch (error) {
    entriesContainer.replaceChildren(
      createTextElement('p', 'form-message', error.message || 'Could not load entries.'),
    );
  }
}

function appendFeedbackCard(container, feedback, isInstructor, onAcknowledge) {
  const card = document.createElement('article');
  card.className = 'tracker-entry feedback-entry';
  card.append(createTextElement('h3', '', isInstructor
    ? feedback.student_username
    : feedback.club_name));
  const meta = isInstructor
    ? `Given ${feedback.created_at}${feedback.acknowledged_at
      ? ` · Acknowledged ${feedback.acknowledged_at}`
      : ' · Awaiting acknowledgement'}`
    : `From ${feedback.instructor_username} · ${feedback.created_at}`;
  card.append(createTextElement('p', 'tracker-meta', meta));
  if (!isInstructor) {
    card.append(
      createTextElement(
        'p',
        'tracker-meta',
        feedback.acknowledged_at
          ? `You acknowledged receipt on ${feedback.acknowledged_at}.`
          : 'Awaiting your acknowledgement.',
      ),
    );
  }
  card.append(createTextElement('p', 'tracker-detail', feedback.feedback));
  if (feedback.work_on) {
    card.append(createTextElement('h4', '', 'Work on'));
    card.append(createTextElement('p', 'tracker-detail', feedback.work_on));
  }
  if (!isInstructor && !feedback.acknowledged_at) {
    const acknowledge = createTextElement(
      'button',
      '',
      "I've received this feedback",
    );
    acknowledge.type = 'button';
    acknowledge.addEventListener('click', () => onAcknowledge(feedback.id, acknowledge));
    card.append(acknowledge);
  }
  container.append(card);
}

async function loadFeedbackPage(homePage, user) {
  const heading = homePage.querySelector('[data-feedback-heading]');
  const description = homePage.querySelector('[data-feedback-description]');
  const container = homePage.querySelector('[data-feedback-content]');
  const isInstructor = user.role === 'instructor';
  homePage.querySelector('[data-page-title]').textContent =
    isInstructor ? 'Student feedback' : 'Personal feedback';
  homePage.querySelector('[data-page-kicker]').textContent =
    isInstructor ? 'CLUB FEEDBACK' : 'COACH REVIEW';
  heading.textContent = isInstructor ? 'Student feedback' : 'Personal feedback';
  description.textContent = isInstructor
    ? 'Give individual students clear feedback and specific areas to work on.'
    : 'Review instructor feedback and acknowledge when you have received it.';
  container.replaceChildren();
  try {
    const data = await apiRequest('/api/feedback');
    if (isInstructor) {
      if (!data.club) {
        container.append(
          createTextElement(
            'p',
            'empty-state',
            'Create a club from your instructor dashboard to give student feedback.',
          ),
        );
        return;
      }
      const form = document.createElement('form');
      form.className = 'tracker-form';
      const grid = document.createElement('div');
      grid.className = 'tracker-form-grid';
      const studentLabel = document.createElement('label');
      studentLabel.className = 'tracker-field';
      studentLabel.append(document.createTextNode('Student'));
      const studentSelect = document.createElement('select');
      studentSelect.name = 'student_id';
      studentSelect.required = true;
      for (const student of data.students) {
        const option = document.createElement('option');
        option.value = student.id;
        option.textContent = student.username;
        studentSelect.append(option);
      }
      studentLabel.append(studentSelect);
      grid.append(studentLabel);
      for (const [name, labelText, required] of [
        ['feedback', 'Feedback', true],
        ['work_on', 'What to work on', false],
      ]) {
        const label = document.createElement('label');
        label.className = 'tracker-field';
        label.append(document.createTextNode(labelText));
        const input = document.createElement('textarea');
        input.name = name;
        input.maxLength = name === 'feedback' ? 3000 : 2000;
        input.required = required;
        label.append(input);
        grid.append(label);
      }
      const message = createTextElement('p', 'form-message', '');
      message.setAttribute('role', 'status');
      const submit = createTextElement('button', '', 'Send feedback');
      submit.type = 'submit';
      submit.disabled = !data.students.length;
      form.append(grid, message, submit);
      if (!data.students.length) {
        message.textContent = 'There are no students in this club yet.';
      }
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        submit.disabled = true;
        const payload = Object.fromEntries(new FormData(form).entries());
        payload.student_id = Number(payload.student_id);
        try {
          await apiRequest(`/api/clubs/${data.club.id}/feedback`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          await loadFeedbackPage(homePage, user);
        } catch (error) {
          message.textContent = error.message || 'Could not send feedback.';
          submit.disabled = false;
        }
      });
      container.append(form, createTextElement('h3', '', 'Feedback sent'));
      if (!data.feedback.length) {
        container.append(createTextElement('p', 'empty-state', 'No feedback sent yet.'));
      }
      for (const item of data.feedback) {
        appendFeedbackCard(container, item, true);
      }
      return;
    }

    if (!data.feedback.length) {
      container.append(createTextElement('p', 'empty-state', 'You have no feedback yet.'));
    }
    for (const item of data.feedback) {
      appendFeedbackCard(container, item, false, async (feedbackId, button) => {
        button.disabled = true;
        try {
          await apiRequest(`/api/feedback/${feedbackId}/acknowledge`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({}),
          });
          await loadFeedbackPage(homePage, user);
        } catch (error) {
          button.disabled = false;
          description.textContent =
            error.message || 'Could not acknowledge this feedback.';
        }
      });
    }
  } catch (error) {
    container.replaceChildren(
      createTextElement(
        'p',
        'form-message',
        error.message || 'Could not load personal feedback.',
      ),
    );
  }
}

function addLibraryText(parent, tagName, className, value) {
  const element = document.createElement(tagName);
  element.className = className;
  element.textContent = value || '—';
  parent.append(element);
  return element;
}

function addKataMoveRow(body, move) {
  const row = body.insertRow();
  const values = [
    move.Move_Number,
    move.Executing_Side,
    move.Stance_Japanese,
    move.Technique_English,
    move.Target_Level,
    move.Kiai,
    move.Direction_Turn_Visual,
    move.Stance_Footwork_Visual,
  ];
  values.forEach((value, index) => {
    const cell = row.insertCell();
    if (index === 0) {
      cell.className = 'move-number-cell';
      cell.textContent = value || '—';
    } else if (index === 3) {
      const english = document.createElement('span');
      english.className = 'move-technique-english';
      english.textContent = value || '—';
      const japanese = document.createElement('small');
      japanese.textContent = move.Technique_Japanese || '—';
      cell.append(english, japanese);
    } else {
      cell.textContent = value || '—';
    }
  });
}

async function loadKataLibrary(homePage) {
  const container = homePage.querySelector('[data-kata-list]');
  try {
    const data = await apiRequest('/api/katas');
    container.replaceChildren();
    for (const kata of data.katas) {
      const accordion = document.createElement('details');
      accordion.className = 'library-accordion kata-accordion';
      const summary = document.createElement('summary');
      summary.className = 'library-summary';
      const heading = document.createElement('span');
      heading.className = 'accordion-heading';
      addLibraryText(heading, 'span', 'accordion-title', kata.name);
      addLibraryText(heading, 'span', 'accordion-kanji', kata.kanji);
      const count = document.createElement('span');
      count.className = 'accordion-count';
      count.textContent = `${kata.moves.length} moves`;
      summary.append(heading, count);
      addLibraryText(
        summary,
        'span',
        'accordion-subtitle',
        `${kata.meaning} · ${kata.tier} · ${kata.embusen}`,
      );

      const body = document.createElement('div');
      body.className = 'accordion-body';
      const scroll = document.createElement('div');
      scroll.className = 'kata-table-scroll';
      const table = document.createElement('table');
      table.className = 'kata-move-table';
      const tableHead = table.createTHead();
      const headerRow = tableHead.insertRow();
      [
        'Move',
        'Side',
        'Stance',
        'Technique',
        'Target',
        'Kiai',
        'Direction / turn',
        'Footwork',
      ].forEach((label) => {
        const header = document.createElement('th');
        header.scope = 'col';
        header.textContent = label;
        headerRow.append(header);
      });
      const tableBody = table.createTBody();
      for (const move of kata.moves) addKataMoveRow(tableBody, move);
      scroll.append(table);
      body.append(scroll);
      accordion.append(summary, body);
      container.append(accordion);
    }
  } catch (error) {
    container.replaceChildren();
    addLibraryText(container, 'p', 'empty-state', error.message || 'Could not load the kata library.');
    homePage.querySelector('[data-home-status]').textContent = 'Could not load the kata library.';
  }
}

function addTechniqueCard(container, technique) {
  const card = document.createElement('article');
  card.className = 'technique-card';
  const heading = document.createElement('div');
  heading.className = 'technique-card-heading';
  addLibraryText(heading, 'h3', 'technique-name', technique.Technique_English);
  addLibraryText(heading, 'span', 'technique-japanese', technique.Technique_Japanese);
  card.append(heading);
  addLibraryText(card, 'p', 'technique-kanji', technique.Japanese_Kanji);
  addLibraryText(card, 'p', 'technique-target', technique.Target_or_Weight_Distribution);
  addLibraryText(card, 'p', 'technique-mechanics', technique.Execution_Mechanics);
  const usage = document.createElement('p');
  usage.className = 'technique-usage';
  addLibraryText(usage, 'strong', 'technique-field-label', 'Syllabus use');
  addLibraryText(usage, 'span', 'technique-usage-text', technique.Primary_Usage_in_Syllabus);
  card.append(usage);
  container.append(card);
}

async function loadTechniqueLibrary(homePage) {
  const container = homePage.querySelector('[data-technique-list]');
  try {
    const data = await apiRequest('/api/techniques');
    container.replaceChildren();
    for (const category of data.categories) {
      const accordion = document.createElement('details');
      accordion.className = 'library-accordion technique-category';
      const summary = document.createElement('summary');
      summary.className = 'library-summary';
      addLibraryText(summary, 'span', 'accordion-title', category.name);
      const count = document.createElement('span');
      count.className = 'accordion-count';
      count.textContent = `${category.techniques.length} techniques`;
      summary.append(count);
      const cards = document.createElement('div');
      cards.className = 'technique-card-grid accordion-body';
      for (const technique of category.techniques) addTechniqueCard(cards, technique);
      accordion.append(summary, cards);
      container.append(accordion);
    }
  } catch (error) {
    container.replaceChildren();
    addLibraryText(container, 'p', 'empty-state', error.message || 'Could not load the technique library.');
    homePage.querySelector('[data-home-status]').textContent = 'Could not load the technique library.';
  }
}

async function loadStudentClubs() {
  const clubList = document.querySelector('[data-student-clubs]');
  const message = document.querySelector('[data-club-message]');
  try {
    const data = await apiRequest('/api/student/clubs');
    clubList.replaceChildren();
    const canViewPlans = data.clubs.some((club) => club.can_view_plans);
    for (const link of document.querySelectorAll('[data-student-lesson-plan-nav]')) {
      link.hidden = !canViewPlans;
    }
    if (!data.clubs.length) {
      const emptyState = document.createElement('p');
      emptyState.className = 'empty-state';
      emptyState.textContent = 'You have not joined a club yet.';
      clubList.append(emptyState);
    } else {
      for (const club of data.clubs) {
        const card = document.createElement('article');
        card.className = 'club-card';
        const heading = document.createElement('h3');
        const clubLink = createTextElement('a', '', club.name);
        clubLink.href = `/clubs/${club.id}`;
        heading.append(clubLink);
        card.append(heading);
        card.append(
          createTextElement(
            'p',
            '',
            `Instructor: ${club.instructor_username} · Your role: ${club.club_role}`,
          ),
        );
        const links = document.createElement('p');
        const clubCalendarLink = createTextElement('a', '', 'Club calendar');
        clubCalendarLink.href = `/clubs/${club.id}/calendar`;
        links.append(clubCalendarLink);
        if (club.can_view_plans) {
          links.append(document.createTextNode(' · '));
          const plansLink = createTextElement('a', '', 'Lesson plans');
          plansLink.href = `/lesson-plans?club_id=${club.id}`;
          links.append(plansLink);
        }
        card.append(links);
        appendLeaveClubButton(card, club);
        clubList.append(card);
      }
    }
    const updates = document.querySelector('[data-student-events]');
    if (updates) {
      updates.replaceChildren();
      let eventCount = 0;
      for (const club of data.clubs) {
        try {
          const eventData = await apiRequest(`/api/clubs/${club.id}/events`);
          for (const event of eventData.events) {
            addClubCard(
              updates,
              `${club.name}: ${event.title}`,
              `${event.starts_at.replace('T', ' ')}${event.location ? ` · ${event.location}` : ''}`,
            );
            eventCount += 1;
          }
        } catch (error) {
          updates.append(
            createTextElement(
              'p',
              'form-message',
              error.message || `Could not load updates from ${club.name}.`,
            ),
          );
        }
      }
      if (eventCount === 0 && !updates.querySelector('.form-message')) {
        updates.append(createTextElement('p', 'empty-state', 'No club updates yet.'));
      }
      const calendarLink = createTextElement('a', '', 'View all calendar events');
      calendarLink.href = '/calendar';
      updates.append(calendarLink);
    }
  } catch (error) {
    message.textContent = error.message || 'Could not load your clubs.';
  }
}

async function loadInstructorClub() {
  const createForm = document.querySelector('[data-create-club]');
  const clubDetails = document.querySelector('[data-instructor-club]');
  const message = document.querySelector('[data-club-message]');
  try {
    const data = await apiRequest('/api/instructor/club');
    if (!data.club) {
      createForm.hidden = false;
      clubDetails.hidden = true;
      return;
    }
    createForm.hidden = true;
    clubDetails.hidden = false;
    clubDetails.querySelector('[data-club-id]').textContent = data.club.id;
    clubDetails.querySelector('[data-club-name]').textContent = data.club.name;
    clubDetails.querySelector('[data-invite-code]').textContent = data.club.invite_code;
    clubDetails.querySelector('[data-instructor-club-page]').href =
      `/clubs/${data.club.id}`;
    clubDetails.querySelector('[data-instructor-club-calendar]').href =
      `/clubs/${data.club.id}/calendar`;
    const members = clubDetails.querySelector('[data-club-members]');
    members.replaceChildren();
    if (data.club.members.length === 0) {
      members.append(createTextElement('p', 'empty-state', 'No students have joined yet.'));
    } else {
      for (const member of data.club.members) {
        const row = document.createElement('p');
        const rank = member.grade ? ` · ${member.grade}` : '';
        row.textContent = `${member.username} · ${member.club_role}${rank}`;
        members.append(row);
      }
    }
  } catch (error) {
    message.textContent = error.message || 'Could not load your club.';
  }
}

function configureRoleSwitch(container, user) {
  const button = container.querySelector('[data-switch-role]');
  if (!button || !user.roles.includes(button.dataset.switchRole)) return;
  button.hidden = false;
  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      await apiRequest('/api/switch-role', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ role: button.dataset.switchRole }),
      });
      window.location.assign(
        button.dataset.switchRole === 'instructor'
          ? '/instructor/dashboard'
          : '/student/dashboard',
      );
    } catch (error) {
      window.alert(error.message || 'Could not switch views.');
      button.disabled = false;
    }
  });
}

function renderStudentProfile(profile, summary) {
  summary.replaceChildren();
  const details = [
    `Age: ${profile.age}`,
    `Height: ${profile.height_cm} cm`,
    `Weight: ${profile.weight_kg} kg`,
    `Email: ${profile.email}`,
    `Mobile: ${profile.mobile_country_code} ${profile.mobile_number}`,
  ];
  for (const detail of details) {
    const paragraph = document.createElement('p');
    paragraph.className = 'profile-detail';
    paragraph.textContent = detail;
    summary.append(paragraph);
  }
}

async function loadStudentProfile() {
  const profilePage = document.querySelector('[data-student-profile-page]');
  const profileForm = document.querySelector('[data-profile-form]');
  const summary = document.querySelector('[data-profile-summary]');
  const pageMessage = document.querySelector('[data-profile-message]');

  try {
    const data = await apiRequest('/api/student/profile');
    const profile = data.profile;
    if (profileForm) {
      for (const field of ['height_cm', 'weight_kg', 'date_of_birth', 'email']) {
        profileForm.elements.namedItem(field).value = profile ? profile[field] : '';
      }
      const countrySelect = profileForm.elements.namedItem('mobile_country');
      const phoneInput = profileForm.elements.namedItem('mobile_number');
      if (profile) {
        const phone = getStoredPhone(profile);
        countrySelect.value = `${phone.countryCode}|${phone.dialCode}`;
        phoneInput.value = phone.number;
      } else {
        countrySelect.value = '';
        phoneInput.value = '';
      }
      const ageMessage = profileForm.querySelector('[data-profile-age]');
      ageMessage.textContent = profile ? `Your age: ${profile.age}` : '';
      profileForm.elements.namedItem('notifications_opt_in').checked =
        Boolean(profile && profile.notifications_opt_in);
    }
    if (summary) {
      if (profile) renderStudentProfile(profile, summary);
      else summary.innerHTML = '<p class="empty-state">Complete your profile to get started.</p>';
    }
    return profile;
  } catch (error) {
    if (pageMessage) pageMessage.textContent = error.message || 'Could not load your profile.';
    if (summary) summary.textContent = error.message || 'Could not load your profile.';
    return null;
  }
}

const profilePage = document.querySelector('[data-student-profile-page]');

if (profilePage) {
  const loginPath = '/student/login';
  const profileForm = profilePage.querySelector('[data-profile-form]');
  const profileMessage = profilePage.querySelector('[data-profile-message]');

  fetch('/api/me')
    .then(async (response) => {
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Please sign in.');
      configureRoleSwitch(profilePage, data.user);
      await populatePhoneCountries(profileForm.elements.namedItem('mobile_country'));
      await loadStudentProfile();
    })
    .catch(() => window.location.assign(loginPath));

  profileForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submitButton = profileForm.querySelector('button[type="submit"]');
    const formData = new FormData(profileForm);
    const payload = Object.fromEntries(formData.entries());
    const selectedCountry = phoneCountries.find(
      (country) =>
        `${country.countryCode}|${country.dialCode}` === payload.mobile_country,
    );
    if (selectedCountry) {
      payload.mobile_country = selectedCountry.countryCode;
      payload.mobile_country_code = selectedCountry.dialCode;
    }
    payload.notifications_opt_in = formData.has('notifications_opt_in');
    profileMessage.textContent = 'Saving your profile...';
    submitButton.disabled = true;
    try {
      if (!selectedCountry) throw new Error('Select your country or region.');
      await apiRequest('/api/student/profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      await loadStudentProfile();
      profileMessage.textContent = 'Profile saved successfully.';
    } catch (error) {
      profileMessage.textContent = error.message || 'Could not save your profile.';
    } finally {
      submitButton.disabled = false;
    }
  });
}

const notificationsForm = document.querySelector('[data-notifications-form]');

if (notificationsForm) {
  const message = notificationsForm.querySelector('[data-notifications-message]');
  notificationsForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const checkbox = notificationsForm.elements.namedItem('notifications_opt_in');
    const submitButton = notificationsForm.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    message.textContent = 'Saving your preference...';
    try {
      await apiRequest('/api/student/notifications', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ notifications_opt_in: checkbox.checked }),
      });
      message.textContent = 'Notification preference saved.';
    } catch (error) {
      message.textContent = error.message || 'Could not save your preference.';
    } finally {
      submitButton.disabled = false;
    }
  });
}

const joinClubForm = document.querySelector('[data-join-club]');

if (joinClubForm) {
  const message = joinClubForm.querySelector('[data-club-message]');
  const submitButton = joinClubForm.querySelector('button[type="submit"]');
  joinClubForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    message.textContent = 'Joining club...';
    submitButton.disabled = true;
    const inviteCode = new FormData(joinClubForm).get('invite_code');
    try {
      const data = await apiRequest('/api/student/clubs/join', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ invite_code: inviteCode }),
      });
      joinClubForm.reset();
      message.textContent = `You joined ${data.club.name}.`;
      await loadStudentClubs();
    } catch (error) {
      message.textContent = error.message || 'Could not join this club.';
    } finally {
      submitButton.disabled = false;
    }
  });
}

const createClubForm = document.querySelector('[data-create-club]');

if (createClubForm) {
  const message = createClubForm.querySelector('[data-club-message]');
  const submitButton = createClubForm.querySelector('button[type="submit"]');
  createClubForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    message.textContent = 'Setting up your club...';
    submitButton.disabled = true;
    const name = new FormData(createClubForm).get('name');
    try {
      await apiRequest('/api/instructor/club', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name }),
      });
      message.textContent = 'Your club is ready. Share its invite code with students.';
      await loadInstructorClub();
    } catch (error) {
      message.textContent = error.message || 'Could not create your club.';
    } finally {
      submitButton.disabled = false;
    }
  });
}

const dashboard = document.querySelector('[data-dashboard]');

if (dashboard) {
  const role = dashboard.dataset.dashboard;
  const loginPath = role === 'instructor' ? '/instructor/login' : '/student/login';

  fetch('/api/me')
    .then(async (response) => {
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Please sign in.');
      if (data.user.role !== role) {
        window.location.assign(data.user.role === 'instructor' ? '/instructor/dashboard' : '/student/dashboard');
        return;
      }
      configureRoleSwitch(dashboard, data.user);
      dashboard.querySelector('[data-username]').textContent = data.user.username;
      dashboard.querySelector('[data-user-id]').textContent = data.user.id;
      if (role === 'instructor') await loadInstructorClub();
      else {
        const profile = await loadStudentProfile();
        const notificationsForm = document.querySelector('[data-notifications-form]');
        if (notificationsForm && profile) {
          notificationsForm.elements.namedItem('notifications_opt_in').checked =
            profile.notifications_opt_in;
        }
        await loadStudentClubs();
      }
    })
    .catch(() => window.location.assign(loginPath));

  dashboard.querySelector('[data-sign-out]').addEventListener('click', async () => {
    try {
      await apiRequest('/api/logout', { method: 'POST' });
      window.location.assign(loginPath);
    } catch (error) {
      window.alert(error.message || 'The server could not be reached.');
    }
  });
}
