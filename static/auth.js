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
    '/training': ['training', 'TRAINING', 'Training'],
    '/kata': ['kata', 'TECHNIQUE', 'Kata'],
    '/techniques': ['techniques', 'TECHNIQUE', 'Techniques'],
    '/kumite': ['kumite', 'SPARRING', 'Kumite'],
    '/feedback': ['feedback', 'COACH REVIEW', 'Personal feedback'],
    '/training-plan': ['training-plan', 'PROGRAMME', 'Training plan'],
    '/nutrition': ['nutrition', 'FUEL', 'Nutrition'],
  };
  const currentPath = window.location.pathname;
  const [pageName, pageKicker, pageTitle] = pageNames[currentPath] || pageNames['/'];

  for (const page of homePage.querySelectorAll('[data-app-page]')) {
    page.hidden = page.dataset.appPage !== pageName;
  }
  for (const link of homePage.querySelectorAll('[data-nav-page]')) {
    link.classList.toggle('active', link.dataset.navPage === pageName);
  }
  homePage.querySelector('[data-page-kicker]').textContent = pageKicker;
  if (pageName === 'home') {
    homePage.querySelector('[data-page-title]').innerHTML =
      'Good training, <span data-home-name>athlete</span>.';
  } else {
    homePage.querySelector('[data-page-title]').textContent = pageTitle;
  }
  if (pageName === 'kata') loadKataLibrary(homePage);
  if (pageName === 'techniques') loadTechniqueLibrary(homePage);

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
        return;
      }
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Could not load your account.');
      const user = data.user;
      homePage.querySelector('[data-sidebar-username]').textContent = user.username;
      homePage.querySelector('[data-sidebar-auth]').textContent =
        user.role === 'instructor' ? 'Instructor view' : 'Student view';
      homePage.querySelector('[data-sidebar-auth]').href =
        user.role === 'instructor' ? '/instructor/dashboard' : '/student/dashboard';
      const homeName = homePage.querySelector('[data-home-name]');
      if (homeName) homeName.textContent = user.username;
      homePage.querySelector('[data-sign-out-app]').hidden = false;
      if (pageName === 'club') await loadAppClub(homePage, user);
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
    payload.also_student = formData.has('also_student');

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

async function loadAppClub(homePage, user) {
  const container = homePage.querySelector('[data-club-page-content]');
  const message = homePage.querySelector('[data-club-page-message]');
  try {
    if (user.role === 'instructor') {
      const data = await apiRequest('/api/instructor/club');
      if (!data.club) {
        container.innerHTML =
          '<p class="empty-state">You have not created a club yet. <a href="/instructor/dashboard">Set up your club</a>.</p>';
        return;
      }
      container.innerHTML =
        `<article class="club-card"><h3>${escapeHtml(data.club.name)}</h3>` +
        `<p>Invite code: <strong>${escapeHtml(data.club.invite_code)}</strong></p>` +
        `<p>${data.club.members.length} member${data.club.members.length === 1 ? '' : 's'}</p></article>`;
      return;
    }

    const data = await apiRequest('/api/student/clubs');
    container.replaceChildren();
    if (!data.clubs.length) {
      container.innerHTML =
        '<p class="empty-state">You have not joined a club yet. <a href="/student/dashboard">Manage club membership</a>.</p>';
      return;
    }
    for (const club of data.clubs) {
      addClubCard(
        container,
        club.name,
        `Instructor: ${club.instructor_username} · Club ID: ${club.id}`,
      );
    }
  } catch (error) {
    message.textContent = error.message || 'Could not load club information.';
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
    if (!data.clubs.length) {
      const emptyState = document.createElement('p');
      emptyState.className = 'empty-state';
      emptyState.textContent = 'You have not joined a club yet.';
      clubList.append(emptyState);
      return;
    }
    for (const club of data.clubs) {
      addClubCard(
        clubList,
        club.name,
        `Instructor: ${club.instructor_username} · Club ID: ${club.id}`,
      );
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
    const members = clubDetails.querySelector('[data-club-members]');
    members.replaceChildren();
    if (!data.club.members.length) {
      const emptyState = document.createElement('p');
      emptyState.className = 'empty-state';
      emptyState.textContent = 'No students have joined yet.';
      members.append(emptyState);
      return;
    }
    for (const member of data.club.members) {
      addClubCard(members, member.username, `Student ID: ${member.id}`);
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
