// Escalation to an external model, for the offline assistant demo (prototype).
//
// The smart home model answers a request it cannot act on with a refusal («Я пока не умею …») and calls no tool
// for it. Such a turn goes to a bigger model over an OpenAI-compatible /chat/completions, and its answer is what
// the user gets instead. Nothing else in the graph changes: the house commands never leave the local model.
#pragma once

#include <cctype>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>

#include <unistd.h>

namespace escalation {

struct Config {
  std::string url;  // empty: no escalation
  std::string model;
  std::string token;
  int timeout_s = 60;

  bool Enabled() const { return !url.empty() && !model.empty(); }
};

inline bool IsRefusal(const std::string& text) {
  static const char* const kMarkers[] = {
    "не умею", "только управля", "управляю умным домом", "управляю устройствами", "только с умным домом",
    "могу помочь только", "пошло не так"
  };
  std::string lower;
  lower.reserve(text.size());
  for (unsigned char c : text) {
    lower.push_back(static_cast<char>(std::tolower(c)));
  }
  for (const char* marker : kMarkers) {
    if (lower.find(marker) != std::string::npos) {
      return true;
    }
  }
  return false;
}

inline std::string JsonEscape(const std::string& value) {
  std::string out;
  out.reserve(value.size() + 8);
  for (unsigned char c : value) {
    switch (c) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (c < 0x20) {
          char buffer[8];
          std::snprintf(buffer, sizeof(buffer), "\\u%04x", c);
          out += buffer;
        } else {
          out.push_back(static_cast<char>(c));
        }
    }
  }
  return out;
}

// The content of the first choice of an OpenAI-compatible reply: a hand parse, enough for a prototype.
inline std::string ExtractContent(const std::string& json) {
  const auto key = json.find("\"content\":\"");
  if (key == std::string::npos) {
    return {};
  }
  std::string out;
  for (size_t i = key + 11; i < json.size(); ++i) {
    const char c = json[i];
    if (c == '"') {
      break;
    }
    if (c == '\\' && i + 1 < json.size()) {
      const char next = json[++i];
      if (next == 'n') {
        out.push_back('\n');
      } else if (next == 't') {
        out.push_back('\t');
      } else if (next == 'u') {
        i += 4;  // \uXXXX is not decoded: the assistant answers in plain Russian
      } else {
        out.push_back(next);
      }
      continue;
    }
    out.push_back(c);
  }
  return out;
}

// A blocking POST through the curl binary: no extra build wiring for one prototype call.
inline std::string Ask(const Config& config, const std::string& question) {
  char path[] = "/tmp/gigaedge_escalate_XXXXXX";
  const int fd = ::mkstemp(path);
  if (fd < 0) {
    return {};
  }
  ::close(fd);
  {
    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    out << "{\"model\":\"" << JsonEscape(config.model)
        << "\",\"stream\":false,\"max_tokens\":160,\"temperature\":0.3,\"messages\":["
        << "{\"role\":\"system\",\"content\":\"Ты голосовой помощник в доме. Отвечай только по-русски, кратко, "
        << "одно-два предложения, без markdown. Если факта не знаешь (погода, новости, курсы) — так и скажи, "
        << "не выдумывай.\"},"
        << "{\"role\":\"user\",\"content\":\"" << JsonEscape(question) << "\"}]}";
  }
  std::string command = "curl -sS --max-time " + std::to_string(config.timeout_s) + " -X POST '" + config.url
    + "' -H 'Content-Type: application/json'";
  if (!config.token.empty()) {
    command += " -H 'Authorization: Bearer " + config.token + "'";
  }
  command += " --data-binary @";
  command += path;
  std::string response;
  if (FILE* pipe = ::popen(command.c_str(), "r")) {
    char buffer[4096];
    size_t read = 0;
    while ((read = std::fread(buffer, 1, sizeof(buffer), pipe)) > 0) {
      response.append(buffer, read);
    }
    ::pclose(pipe);
  }
  std::remove(path);
  return ExtractContent(response);
}

}  // namespace escalation
