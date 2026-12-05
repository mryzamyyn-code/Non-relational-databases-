// Этап 3. Диагностика MongoDB в mongosh (вариант 2: schedules, group_id).
// Запуск:  mongosh "mongodb://localhost:27017" diagnostics.mongosh.js
// Сначала выполните python monitor.py, чтобы в базе были учебные данные.

print("== ping ==");
printjson(db.runCommand({ ping: 1 }));

print("== serverStatus: connections / opcounters ==");
try {
  printjson(db.serverStatus().connections);
  printjson(db.serverStatus().opcounters);
} catch (e) {
  print("serverStatus недоступен (нет прав): " + e.message);
}

db = db.getSiblingDB("lab14_monitoring");
const q = { source: "lab14", group_id: 25 };

try { db.schedules.dropIndex("source_1_group_id_1"); } catch (e) { /* индекса нет */ }

function show(title) {
  const ex = db.schedules.find(q).explain("executionStats");
  const s = ex.executionStats;
  print(`== ${title} ==`);
  printjson({
    winningPlan: ex.queryPlanner.winningPlan,
    nReturned: s.nReturned,
    totalDocsExamined: s.totalDocsExamined,
    totalKeysExamined: s.totalKeysExamined,
    executionTimeMillis: s.executionTimeMillis,
  });
}

show("ДО индекса (ожидается COLLSCAN)");
db.schedules.createIndex({ source: 1, group_id: 1 });
show("ПОСЛЕ индекса (ожидается IXSCAN + FETCH)");