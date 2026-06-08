const socket = io({ transports: ["websocket", "polling"] });

let currentUser = localStorage.getItem("wordle_user") || "";
let totalScore = 0;
let currentRoom = "";
let currentMode = "single";
let currentGame = null;
let countdownTimer = null;
let isRoundLocked = false;

const $ = (id) => document.getElementById(id);

function toast(message) {
  const el = $("toast");
  el.textContent = message;
  el.classList.remove("hidden");
  clearTimeout(el._timer);
  el._timer = setTimeout(() => el.classList.add("hidden"), 2600);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    credentials: "same-origin",
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.message || "請求失敗");
  return data;
}

function setLoggedIn(username, score = 0) {
  currentUser = username;
  totalScore = score || 0;
  localStorage.setItem("wordle_user", username);
  $("authSection").classList.add("hidden");
  $("mainSection").classList.remove("hidden");
  $("userPanel").classList.remove("hidden");
  $("currentUserText").textContent = username;
  $("totalScoreText").textContent = totalScore;
  socket.emit("get_rooms_list");
  loadLeaderboard();
  loadAccountInfo();
}

function setLoggedOut() {
  currentUser = "";
  totalScore = 0;
  currentRoom = "";
  localStorage.removeItem("wordle_user");
  $("authSection").classList.remove("hidden");
  $("mainSection").classList.add("hidden");
  $("userPanel").classList.add("hidden");
}

function switchTab(tabId) {
  document.querySelectorAll(".tab").forEach(btn => btn.classList.toggle("active", btn.dataset.tab === tabId));
  document.querySelectorAll(".tab-pane").forEach(pane => pane.classList.toggle("active", pane.id === tabId));
  if (tabId === "leaderTab") loadLeaderboard();
  if (tabId === "accountTab") loadAccountInfo();
}

function makeGame(mount, title, subtitle, { showTimer = false, battle = false } = {}) {
  mount.innerHTML = "";
  const node = $("gameTemplate").content.cloneNode(true);
  mount.appendChild(node);
  const root = mount.querySelector(".game-card");
  const game = {
    root,
    title: root.querySelector(".game-title"),
    subtitle: root.querySelector(".game-subtitle"),
    timerBox: root.querySelector(".timer"),
    timerText: root.querySelector(".timerText"),
    scoreboard: root.querySelector(".scoreboard"),
    message: root.querySelector(".game-message"),
    board: root.querySelector(".board"),
    input: root.querySelector(".guessInput"),
    guessBtn: root.querySelector(".guessBtn"),
    skipBtn: root.querySelector(".skipBtn"),
    keyboard: root.querySelector(".keyboard"),
    battle,
    row: 0,
    keyStatus: {},
  };
  game.title.textContent = title;
  game.subtitle.textContent = subtitle;
  game.timerBox.classList.toggle("hidden", !showTimer);
  game.guessBtn.addEventListener("click", submitGuess);
  game.input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") submitGuess();
  });
  game.input.addEventListener("input", () => {
    game.input.value = game.input.value.toUpperCase().replace(/[^A-Z]/g, "").slice(0, 5);
  });
  game.skipBtn.addEventListener("click", () => {
    if (!currentRoom) return;
    socket.emit("skip_word", { room_id: currentRoom, username: currentUser });
    resetBoard(game);
    setMessage("已換下一題");
  });
  renderKeyboard(game);
  resetBoard(game);
  currentGame = game;
  setTimeout(() => game.input.focus(), 100);
  return game;
}

function resetBoard(game = currentGame) {
  if (!game) return;
  game.row = 0;
  game.keyStatus = {};
  game.board.innerHTML = "";
  game.board.classList.toggle("battle-board", game.battle);
  if (game.battle) {
    game.skipBtn.classList.add("hidden");
  } else {
    game.skipBtn.classList.remove("hidden");
    for (let r = 0; r < 6; r++) {
      const row = document.createElement("div");
      row.className = "row";
      for (let c = 0; c < 5; c++) {
        const tile = document.createElement("div");
        tile.className = "tile";
        row.appendChild(tile);
      }
      game.board.appendChild(row);
    }
  }
  renderKeyboard(game);
}

function renderKeyboard(game = currentGame) {
  if (!game) return;
  const rows = ["QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"];
  game.keyboard.innerHTML = "";
  rows.forEach(rowText => {
    const row = document.createElement("div");
    row.className = "key-row";
    [...rowText].forEach(ch => {
      const key = document.createElement("button");
      key.className = `key ${game.keyStatus[ch] || ""}`;
      key.type = "button";
      key.textContent = ch;
      key.addEventListener("click", () => {
        if (game.input.value.length < 5) game.input.value += ch;
        game.input.focus();
      });
      row.appendChild(key);
    });
    game.keyboard.appendChild(row);
  });
}

function rankStatus(oldStatus, newStatus) {
  const rank = { "": 0, gray: 1, yellow: 2, green: 3 };
  return rank[newStatus] > rank[oldStatus || ""] ? newStatus : oldStatus;
}

function applyDetailsToRow(rowEl, details, owner = "") {
  [...rowEl.children].forEach((tile, i) => {
    const d = details[i];
    tile.textContent = d.letter;
    tile.className = `tile ${d.status}`;
    if (owner === currentUser) tile.classList.add("owner");
  });
}

function updateKeyboard(details) {
  if (!currentGame) return;
  details.forEach(d => {
    currentGame.keyStatus[d.letter] = rankStatus(currentGame.keyStatus[d.letter], d.status);
  });
  renderKeyboard(currentGame);
}

function setMessage(msg) {
  if (currentGame) currentGame.message.textContent = msg || "";
}

function submitGuess() {
  if (!currentGame || !currentRoom || isRoundLocked) return;
  const guess = currentGame.input.value.trim().toUpperCase();
  if (guess.length !== 5) {
    toast("請輸入 5 個英文字母");
    currentGame.input.focus();
    return;
  }
  socket.emit("submit_guess", { room_id: currentRoom, username: currentUser, guess });
  currentGame.input.value = "";
  currentGame.input.focus();
}

function renderScoreboard(data) {
  if (!currentGame) return;
  currentGame.scoreboard.innerHTML = "";
  Object.entries(data || {}).forEach(([user, info]) => {
    const item = document.createElement("div");
    item.className = "score-item";
    const score = typeof info === "object" ? info.score : info;
    const guessCount = typeof info === "object" && info.guess_count !== undefined ? `｜猜 ${info.guess_count}` : "";
    item.innerHTML = `<span>${user}</span>：<b>${score}</b>${guessCount}`;
    currentGame.scoreboard.appendChild(item);
  });
}

function startCountdown(endTime) {
  clearInterval(countdownTimer);
  const tick = () => {
    if (!currentGame) return;
    const left = Math.max(0, Math.floor((endTime - Date.now()) / 1000));
    const m = String(Math.floor(left / 60)).padStart(2, "0");
    const s = String(left % 60).padStart(2, "0");
    currentGame.timerText.textContent = `${m}:${s}`;
    if (left <= 0) clearInterval(countdownTimer);
  };
  tick();
  countdownTimer = setInterval(tick, 500);
}

function renderWaitingRoom(data) {
  currentRoom = data.room_id || currentRoom;
  $("waitingRoomCard").classList.remove("hidden");
  $("waitingRoomId").textContent = currentRoom;
  $("playersList").innerHTML = "";
  (data.players || []).forEach(p => {
    const pill = document.createElement("span");
    pill.className = "pill";
    pill.textContent = p === data.host ? `${p}（房主）` : p;
    $("playersList").appendChild(pill);
  });
  const isHost = data.host === currentUser;
  $("startFrenzyBtn").disabled = !isHost || data.is_playing;
  $("startBattleBtn").disabled = !isHost || data.is_playing;
}

function renderRooms(rooms) {
  const box = $("roomsList");
  box.innerHTML = "";
  if (!rooms || rooms.length === 0) {
    box.innerHTML = `<p class="hint">目前沒有公開房間。</p>`;
    return;
  }
  rooms.forEach(room => {
    const item = document.createElement("div");
    item.className = "room-item";
    item.innerHTML = `
      <div>
        <b>${room.room_id}</b>
        <small>${room.player_count}/${room.max_players} 人｜房主：${room.host}${room.is_playing ? "｜遊戲中" : ""}</small>
      </div>
      <button ${room.is_playing ? "disabled" : ""}>加入</button>
    `;
    item.querySelector("button").addEventListener("click", () => {
      socket.emit("join_game", { room_id: room.room_id, username: currentUser });
    });
    box.appendChild(item);
  });
}

async function loadLeaderboard() {
  const type = $("leaderTypeInput").value;
  const data = await api(`/api/leaderboard?type=${encodeURIComponent(type)}`).catch(err => {
    toast(err.message);
    return [];
  });
  const box = $("leaderboardList");
  box.innerHTML = "";
  if (!data.length) {
    box.innerHTML = `<p class="hint">還沒有排行榜資料。</p>`;
    return;
  }
  data.forEach((row, idx) => {
    const el = document.createElement("div");
    el.className = "leader-row";
    el.innerHTML = `<span>#${idx + 1} ${row.username}</span><b>${row.score}</b>`;
    box.appendChild(el);
  });
}

async function loadAccountInfo() {
  if (!currentUser) return;
  const data = await api(`/api/account_info?username=${encodeURIComponent(currentUser)}`).catch(err => {
    $("accountInfo").innerHTML = `<p class="hint">${err.message}</p>`;
    return null;
  });
  if (!data) return;
  const recent = (data.recent_games || []).map(r => `<li>${r.date}｜${r.mode}｜分數 ${r.score}｜${r.is_win ? "勝" : "敗"}</li>`).join("");
  $("accountInfo").innerHTML = `
    <div class="pill-row">
      <span class="pill">總分：${data.total_score}</span>
      <span class="pill">遊玩：${data.games_played}</span>
      <span class="pill">單字勝利：${data.games_won}</span>
      <span class="pill">狂熱賽勝場：${data.frenzy_wins}</span>
      <span class="pill">大亂鬥勝場：${data.battle_wins}</span>
    </div>
    <h3>近 10 場紀錄</h3>
    <ul>${recent || "<li>尚無紀錄</li>"}</ul>
  `;
}

// UI events
$("loginBtn").addEventListener("click", async () => {
  try {
    const data = await api("/api/login", {
      method: "POST",
      body: JSON.stringify({ username: $("usernameInput").value, password: $("passwordInput").value }),
    });
    setLoggedIn(data.username, data.total_score);
    toast(data.message);
  } catch (err) { toast(err.message); }
});

$("registerBtn").addEventListener("click", async () => {
  try {
    const data = await api("/api/register", {
      method: "POST",
      body: JSON.stringify({ username: $("usernameInput").value, password: $("passwordInput").value }),
    });
    toast(data.message);
  } catch (err) { toast(err.message); }
});

$("logoutBtn").addEventListener("click", async () => {
  await api("/api/logout", { method: "POST", body: "{}" }).catch(() => {});
  setLoggedOut();
});

document.querySelectorAll(".tab").forEach(btn => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));

$("startSingleBtn").addEventListener("click", () => {
  if (!currentUser) return toast("請先登入");
  currentMode = "single";
  makeGame($("singleGameMount"), "單人模式", "輸入單字後按 Enter。猜對會自動換下一題。", { showTimer: false });
  socket.emit("join_single_player", { username: currentUser });
});

$("createRoomBtn").addEventListener("click", () => {
  socket.emit("create_room", {
    username: currentUser,
    room_id: $("roomIdInput").value,
    max_players: $("maxPlayersInput").value,
    is_private: $("privateRoomInput").checked,
  });
});

$("joinRoomBtn").addEventListener("click", () => {
  socket.emit("join_game", { username: currentUser, room_id: $("joinRoomInput").value });
});

$("refreshRoomsBtn").addEventListener("click", () => socket.emit("get_rooms_list"));
$("leaveRoomBtn").addEventListener("click", () => socket.emit("leave_room", { room_id: currentRoom, username: currentUser }));
$("startFrenzyBtn").addEventListener("click", () => socket.emit("start_multiplayer_game", { room_id: currentRoom, username: currentUser, mode: "frenzy" }));
$("startBattleBtn").addEventListener("click", () => socket.emit("start_multiplayer_game", { room_id: currentRoom, username: currentUser, mode: "battle" }));
$("leaderTypeInput").addEventListener("change", loadLeaderboard);

// Socket events
socket.on("single_ready", data => {
  currentRoom = data.room_id;
  currentMode = "single";
  totalScore = data.total_score;
  $("totalScoreText").textContent = totalScore;
  setMessage("單人模式已開始");
});

socket.on("create_success", data => {
  currentRoom = data.room_id;
  switchTab("multiTab");
  toast(`房間 ${data.room_id} 建立成功`);
});

socket.on("join_success", data => {
  currentRoom = data.room_id;
  switchTab("multiTab");
  toast(`已加入 ${data.room_id}`);
});

socket.on("left_room", () => {
  currentRoom = "";
  $("waitingRoomCard").classList.add("hidden");
  $("multiGameMount").innerHTML = "";
  currentGame = null;
});

socket.on("update_waiting_room", renderWaitingRoom);
socket.on("update_rooms_list", renderRooms);
socket.on("update_scoreboard", renderScoreboard);
socket.on("update_total_score", data => {
  totalScore = data.total_score || 0;
  $("totalScoreText").textContent = totalScore;
  loadLeaderboard();
});

socket.on("game_started", data => {
  currentRoom = data.room_id || currentRoom;
  currentMode = data.mode;
  isRoundLocked = false;
  if (data.mode === "battle") {
    makeGame($("multiGameMount"), "同題搶答大亂鬥", `第 ${data.current_round || 1} 回合：大家猜同一題，猜過的字不能重複。`, { showTimer: true, battle: true });
  } else {
    makeGame($("multiGameMount"), "限時狂熱賽", "3 分鐘內盡量猜對更多單字。每個玩家題目不同。", { showTimer: true });
  }
  startCountdown(data.end_time);
  setMessage("遊戲開始");
});

socket.on("guess_result", data => {
  if (!currentGame) return;
  const row = currentGame.board.children[currentGame.row];
  if (row) applyDetailsToRow(row, data.details);
  updateKeyboard(data.details);
  currentGame.row += 1;
  if (data.is_correct) {
    setMessage(data.message || "答對了！");
    setTimeout(() => {
      resetBoard();
      setMessage("下一題開始");
    }, 850);
  } else if (data.guesses_exhausted) {
    setMessage(`6 次用完，答案是 ${data.target}，已換下一題`);
    setTimeout(() => resetBoard(), 1300);
  } else {
    setMessage(`${data.message || "繼續加油"}（${data.guess_count}/${data.max_guesses}）`);
  }
});

socket.on("battle_update_grid", data => {
  if (!currentGame) return;
  currentGame.board.innerHTML = "";
  (data.guesses || []).forEach(entry => {
    const owner = document.createElement("div");
    owner.className = "hint";
    owner.textContent = `${entry.username} 猜：${entry.word}`;
    const row = document.createElement("div");
    row.className = "row";
    for (let i = 0; i < 5; i++) row.appendChild(document.createElement("div")).className = "tile";
    applyDetailsToRow(row, entry.details, entry.username);
    currentGame.board.appendChild(owner);
    currentGame.board.appendChild(row);
  });
  if (data.new_guess) updateKeyboard(data.new_guess.details);
});

socket.on("battle_round_over", data => {
  isRoundLocked = true;
  const winnerText = data.winner ? `${data.winner} 答對！` : "時間到，本回合無人答對。";
  setMessage(`${winnerText} 答案：${data.target}，5 秒後進入下一回合。`);
});

socket.on("battle_next_round", data => {
  isRoundLocked = false;
  resetBoard();
  currentGame.subtitle.textContent = `第 ${data.current_round} 回合：大家猜同一題，猜過的字不能重複。`;
  setMessage("新回合開始");
  startCountdown(data.end_time);
});

socket.on("battle_game_over", data => {
  isRoundLocked = false;
  const winners = (data.winners || []).join("、") || "無人得分";
  setMessage(`大亂鬥結束，勝者：${winners}`);
  toast(`大亂鬥結束，勝者：${winners}`);
  loadLeaderboard();
  loadAccountInfo();
});

socket.on("frenzy_game_over", data => {
  const winners = (data.winners || []).join("、") || "無人得分";
  setMessage(`狂熱賽結束，勝者：${winners}`);
  toast(`狂熱賽結束，勝者：${winners}`);
  loadLeaderboard();
  loadAccountInfo();
});

socket.on("word_skipped", data => {
  resetBoard();
  setMessage(data.message || "已換題");
});

socket.on("join_error", data => toast(data.message));
socket.on("guess_error", data => toast(data.message));
socket.on("game_error", data => toast(data.message));
socket.on("admin_target_word", data => toast(`答案：${data.target}`));

// 頁面載入時檢查 session
(async function init() {
  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && document.activeElement === $("passwordInput")) $("loginBtn").click();
  });
  try {
    const data = await api("/api/current_user");
    if (data.status === "success") setLoggedIn(data.username, data.total_score);
    else if (currentUser) setLoggedOut();
  } catch (_) {
    setLoggedOut();
  }
})();
