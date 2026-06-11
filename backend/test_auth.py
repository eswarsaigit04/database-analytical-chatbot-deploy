from app import app

with app.test_client() as c:
    r = c.options("/api/auth/signup", headers={"Origin": "http://localhost:3000"})
    print("OPTIONS /api/auth/signup status:", r.status_code)
    print("CORS header:", r.headers.get("Access-Control-Allow-Origin", "MISSING"))

    r2 = c.post("/api/auth/signup",
        json={"email": "test@test.com", "password": "test1234", "name": "Test", "org_name": "TestOrg"},
        headers={"Origin": "http://localhost:3000"})
    print("POST /api/auth/signup status:", r2.status_code)
    print("Response:", r2.get_data(as_text=True)[:500])
