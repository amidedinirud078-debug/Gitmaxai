export type Language = "en" | "bn";

export const strings: Record<Language, Record<string, string>> = {
  en: {
    brand: "OPBRAIN AI",
    dashboard: "Dashboard",
    chat: "Chat",
    agent: "Coding Agent",
    repositories: "Repositories",
    models: "Models",
    usage: "Usage",
    settings: "Settings",
    admin: "Admin",
    signIn: "Sign in",
    signUp: "Sign up",
    signOut: "Sign out",
    email: "Email",
    password: "Password",
    newChat: "New chat",
    send: "Send",
    stop: "Stop",
    regenerate: "Regenerate",
    language: "Language",
    connectGitHub: "Connect GitHub",
    disconnect: "Disconnect",
    approve: "Approve changes",
    commit: "Commit approved changes",
    createPR: "Create pull request",
    cancelTask: "Cancel task",
  },
  bn: {
    brand: "ওপিব্রেইন এআই",
    dashboard: "ড্যাশবোর্ড",
    chat: "চ্যাট",
    agent: "কোডিং এজেন্ট",
    repositories: "রিপোজিটরি",
    models: "মডেল",
    usage: "ব্যবহার",
    settings: "সেটিংস",
    admin: "অ্যাডমিন",
    signIn: "সাইন ইন",
    signUp: "সাইন আপ",
    signOut: "সাইন আউট",
    email: "ইমেইল",
    password: "পাসওয়ার্ড",
    newChat: "নতুন চ্যাট",
    send: "পাঠান",
    stop: "থামান",
    regenerate: "আবার তৈরি করুন",
    language: "ভাষা",
    connectGitHub: "গিটহাব সংযুক্ত করুন",
    disconnect: "বিচ্ছিন্ন করুন",
    approve: "পরিবর্তন অনুমোদন করুন",
    commit: "অনুমোদিত পরিবর্তন কমিট করুন",
    createPR: "পুল রিকোয়েস্ট তৈরি করুন",
    cancelTask: "কাজ বাতিল করুন",
  },
};

export function getStoredLanguage(): Language {
  if (typeof window === "undefined") return "en";
  return window.localStorage.getItem("opbrain_language") === "bn" ? "bn" : "en";
}

export function storeLanguage(language: Language): void {
  if (typeof window !== "undefined") {
    window.localStorage.setItem("opbrain_language", language);
    window.dispatchEvent(new Event("opbrain-language"));
  }
}

export function t(language: Language, key: string): string {
  return strings[language][key] ?? strings.en[key] ?? key;
}
