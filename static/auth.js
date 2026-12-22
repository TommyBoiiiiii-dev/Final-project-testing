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
        if (pageName === 'members') {
          homePage.querySelector('[data-members-page-content]').textContent =
            'Sign in to manage club members.';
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
      for (const link of homePage.querySelectorAll('[data-instructor-nav]')) {
        link.hidden = user.role !== 'instructor';
      }
      const homeName = homePage.querySelector('[data-home-name]');
      if (homeName) homeName.textContent = user.username;
      homePage.querySelector('[data-sign-out-app]').hidden = false;
      if (pageName === 'club') await loadAppClub(homePage);
      if (pageName === 'members') await loadMembersPage(homePage);
      if (pageName === 'calendar') await loadCalendarPage(homePage);
      if (pageName === 'lesson-plans') await loadLessonPlansPage(homePage);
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

function renderMembershipControls(container, club, members, grades) {
  const section = document.createElement('section');
  section.className = 'club-panel';
  section.append(createTextElement('h3', '', 'Club members'));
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
    actions.append(saveButton, message);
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
    card.append(identity, fields, actions);
    section.append(card);
  }
  if (!members.length) {
    section.append(createTextElement('p', 'empty-state', 'No members have joined yet.'));
  }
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
      data.members,
      data.grades,
    );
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

async function loadAppClub(homePage) {
  const container = homePage.querySelector('[data-club-page-content]');
  const message = homePage.querySelector('[data-club-page-message]');
  try {
    const data = await apiRequest('/api/my-clubs');
    container.replaceChildren();
    if (!data.clubs.length) {
      container.append(
        createTextElement('p', 'empty-state', 'You have not joined or created a club yet.'),
      );
      return;
    }
    for (const club of data.clubs) {
      const card = document.createElement('article');
      card.className = 'club-card';
      card.append(createTextElement('h3', '', club.name));
      card.append(
        createTextElement(
          'p',
          '',
          `Instructor: ${club.instructor_username} · Club ID: ${club.id}`,
        ),
      );
      if (club.invite_code) {
        card.append(
          createTextElement('p', '', `Invite code: ${club.invite_code}`),
        );
      }
      const links = document.createElement('p');
      const clubLinks = [
        ['Calendar', '/calendar'],
        ['Lesson plans', '/lesson-plans'],
      ];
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
      container.append(card);
    }
  } catch (error) {
    message.textContent = error.message || 'Could not load club information.';
  }
}

async function loadCalendarPage(homePage) {
  const container = homePage.querySelector('[data-calendar-content]');
  const clubSelect = homePage.querySelector('[data-calendar-club]');
  const monthLabel = homePage.querySelector('[data-calendar-month]');
  const previousButton = homePage.querySelector('[data-calendar-previous]');
  const nextButton = homePage.querySelector('[data-calendar-next]');
  const addButton = homePage.querySelector('[data-calendar-add-event]');
  const form = homePage.querySelector('[data-calendar-event-form]');
  const formDialog = homePage.querySelector('[data-calendar-form-dialog]');
  const eventDialog = homePage.querySelector('[data-calendar-event-dialog]');
  const formHeading = homePage.querySelector('[data-calendar-form-heading]');
  const formMessage = homePage.querySelector('[data-calendar-form-message]');
  const saveButton = homePage.querySelector('[data-calendar-save]');
  const eventScopeLabel = homePage.querySelector('[data-calendar-event-scope-label]');
  const eventScopeSelect = homePage.querySelector('[data-calendar-event-scope]');
  const eventTitle = homePage.querySelector('[data-calendar-event-title]');
  const eventTypeLabel = homePage.querySelector('[data-calendar-event-type]');
  const eventTime = homePage.querySelector('[data-calendar-event-time]');
  const eventLocation = homePage.querySelector('[data-calendar-event-location]');
  const eventDescription = homePage.querySelector('[data-calendar-event-description]');
  const eventMessage = homePage.querySelector('[data-calendar-event-message]');
  const editEventButton = homePage.querySelector('[data-calendar-edit-event]');
  const deleteEventButton = homePage.querySelector('[data-calendar-delete-event]');
  const state = {
    clubs: [],
    clubId: null,
    currentMonth: new Date(new Date().getFullYear(), new Date().getMonth(), 1),
    events: [],
    selectedEvent: null,
  };

  function selectedClub() {
    return state.clubs.find((club) => club.id === state.clubId);
  }

  function canManageClubEvents() {
    const club = selectedClub();
    return Boolean(club && club.club_role === 'instructor');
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
    form.elements.namedItem('event_id').value = eventToEdit ? eventToEdit.id : '';
    eventScopeLabel.hidden = !canManageClubEvents();
    eventScopeSelect.disabled = Boolean(eventToEdit);
    eventScopeSelect.value = eventToEdit ? eventToEdit.event_type : 'personal';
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
    const club = selectedClub();
    container.replaceChildren();
    clubSelect.closest('label').hidden = state.clubs.length === 0;

    const year = state.currentMonth.getFullYear();
    const month = state.currentMonth.getMonth();
    monthLabel.textContent = state.currentMonth.toLocaleDateString(undefined, {
      month: 'long',
      year: 'numeric',
    });
    addButton.hidden = false;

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
      dayButton.addEventListener('click', () => {
        state.currentMonth = new Date(cellDate.getFullYear(), cellDate.getMonth(), 1);
        renderMonth();
        openEventForm(null, dayKey);
      });
      cell.append(dayButton);
      const dayEvents = state.events.filter((event) => eventDateRangeContains(event, dayKey));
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
          calendarEvent.event_type === 'personal' || canManageClubEvents();
        eventButton.addEventListener('click', () =>
          showEventDetails(calendarEvent, canManage),
        );
        cell.append(eventButton);
      }
      grid.append(cell);
    }
    container.append(grid);
  }

  async function loadEvents() {
    const club = selectedClub();
    const errors = [];
    async function loadEventType(path, label, eventType) {
      try {
        const result = await apiRequest(path);
        if (!Array.isArray(result.events)) {
          throw new Error(`The ${label.toLowerCase()} events response was invalid.`);
        }
        return result.events.map((event) => ({ ...event, event_type: eventType }));
      } catch (error) {
        errors.push(`${label}: ${error.message || 'Could not load events.'}`);
        return [];
      }
    }

    const requests = [
      loadEventType('/api/personal-events', 'Personal events', 'personal'),
      club
        ? loadEventType(`/api/clubs/${club.id}/events`, 'Club events', 'club')
        : Promise.resolve([]),
    ];
    const [personalEvents, clubEvents] = await Promise.all(requests);
    state.events = [...clubEvents, ...personalEvents];
    renderMonth();
    if (errors.length) {
      container.prepend(createTextElement('p', 'form-message', errors.join(' ')));
    }
  }

  function resetEventForm() {
    form.reset();
    form.elements.namedItem('event_id').value = '';
    formHeading.textContent = 'Add event';
    saveButton.textContent = 'Save event';
    formMessage.textContent = '';
    eventScopeSelect.disabled = false;
    eventScopeSelect.value = 'personal';
    eventScopeLabel.hidden = !canManageClubEvents();
  }

  clubSelect.addEventListener('change', async () => {
    state.clubId = clubSelect.value ? Number(clubSelect.value) : null;
    resetEventForm();
    await loadEvents();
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
    const club = selectedClub();
    const calendarEvent = state.selectedEvent;
    if (!calendarEvent || !window.confirm(`Delete "${calendarEvent.title}"?`)) return;
    deleteEventButton.disabled = true;
    eventMessage.textContent = 'Deleting event...';
    try {
      const eventPath =
        calendarEvent.event_type === 'personal'
          ? `/api/personal-events/${calendarEvent.id}`
          : `/api/clubs/${club.id}/events/${calendarEvent.id}`;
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
    const club = selectedClub();
    const eventType = eventScopeSelect.value;
    if (eventType === 'club' && !canManageClubEvents()) return;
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
          : `/api/clubs/${club.id}/events`;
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
    const { clubs } = await apiRequest('/api/my-clubs');
    state.clubs = clubs;
    clubSelect.replaceChildren();
    for (const club of clubs) {
      const option = document.createElement('option');
      option.value = club.id;
      option.textContent = club.name;
      clubSelect.append(option);
    }
    state.clubId = clubs.length ? clubs[0].id : null;
    clubSelect.disabled = clubs.length <= 1;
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

async function loadLessonPlansPage(homePage) {
  const container = homePage.querySelector('[data-lesson-plans-content]');
  container.replaceChildren();
  try {
    const { clubs } = await apiRequest('/api/my-clubs');
    if (!clubs.length) {
      container.append(createTextElement('p', 'empty-state', 'Join a club to access its plans.'));
      return;
    }
    for (const club of clubs) {
      const section = document.createElement('section');
      section.className = 'club-panel';
      section.append(createTextElement('h3', '', club.name));
      if (club.club_role === 'instructor') {
        section.append(createLessonPlanForm(club, () => loadLessonPlansPage(homePage)));
      } else if (!club.can_view_plans) {
        section.append(
          createTextElement('p', 'empty-state', 'Your instructor has not shared lesson plans with you.'),
        );
        container.append(section);
        continue;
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
    } else {
      for (const club of data.clubs) {
        addClubCard(
          clubList,
          club.name,
          `Instructor: ${club.instructor_username} · Club ID: ${club.id}`,
        );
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
      const calendarLink = createTextElement('a', '', 'View club calendar');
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
