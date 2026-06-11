import SuperTokens from "supertokens-web-js";
import EmailPassword from "supertokens-web-js/recipe/emailpassword";
import Session from "supertokens-web-js/recipe/session";

export function initSuperTokens() {
  if (typeof window === "undefined") return;
  SuperTokens.init({
    appInfo: {
      appName: "DataQuery AI",
      apiDomain: process.env.NEXT_PUBLIC_API_URL || "http://localhost:5000",
      apiBasePath: "/api/auth",
    },
    recipeList: [
      EmailPassword.init(),
      Session.init({
        tokenTransferMethod: "cookie",
      }),
    ],
  });
}
