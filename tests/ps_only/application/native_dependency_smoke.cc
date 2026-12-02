#include <libwebsockets.h>
#include <nlohmann/json.hpp>
#include <sqlite3.h>

#include <cstring>
#include <iostream>
#include <string>

namespace {
int CheckValue(void* seen, int count, char** values, char**) {
  if (count != 1 || !values[0]) return 1;
  auto& result = *static_cast<std::string*>(seen);
  result = values[0];
  return 0;
}

bool Expect(sqlite3* db, const char* sql, const char* expected) {
  std::string result;
  if (sqlite3_exec(db, sql, CheckValue, &result, nullptr) != SQLITE_OK) {
    std::cerr << sqlite3_errmsg(db) << '\n';
    return false;
  }
  return result == expected;
}
}  // namespace

int main(int argc, char** argv) {
  if (argc != 2) return 2;
  const auto parsed = nlohmann::json::parse(R"({"seq":"18446744073709551615"})");
  if (parsed.at("seq") != "18446744073709551615") return 1;

  lws_context_creation_info info{};
  info.port = CONTEXT_PORT_NO_LISTEN;
  lws_context* context = lws_create_context(&info);
  if (!context) return 1;
  lws_context_destroy(context);

  if (sqlite3_libversion_number() != SQLITE_VERSION_NUMBER) return 1;
  sqlite3* db = nullptr;
  const int opened = sqlite3_open_v2(argv[1], &db,
      SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, nullptr);
  const bool ready = opened == SQLITE_OK &&
      Expect(db, "PRAGMA journal_mode=WAL", "wal") &&
      Expect(db, "PRAGMA synchronous=FULL; PRAGMA synchronous", "2") &&
      Expect(db, "BEGIN; CREATE TABLE smoke(value TEXT); "
                 "INSERT INTO smoke VALUES('committed'); COMMIT; "
                 "BEGIN; UPDATE smoke SET value='rolled back'; ROLLBACK;", "");
  if (sqlite3_close(db) != SQLITE_OK || !ready) return 1;

  db = nullptr;
  const int reopened = sqlite3_open_v2(argv[1], &db, SQLITE_OPEN_READONLY, nullptr);
  const bool durable = reopened == SQLITE_OK &&
      Expect(db, "SELECT value FROM smoke", "committed") &&
      Expect(db, "PRAGMA quick_check", "ok");
  if (sqlite3_close(db) != SQLITE_OK || !durable) return 1;

  std::cout << "PASS libwebsockets=" << lws_get_library_version()
            << " nlohmann-json=" << NLOHMANN_JSON_VERSION_MAJOR << '.'
            << NLOHMANN_JSON_VERSION_MINOR << '.' << NLOHMANN_JSON_VERSION_PATCH
            << " sqlite=" << sqlite3_libversion() << " WAL FULL reopen\n";
}
