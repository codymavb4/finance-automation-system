import requests
import streamlit as st
import os

class FirebaseAuth:
    def __init__(self):
        # Intentamos leer la clave de secrets (nube) o os.getenv (local)
        # We check streamlit secrets first, then environment variable
        if "FIREBASE_API_KEY" in st.secrets:
             self.api_key = st.secrets["FIREBASE_API_KEY"]
        else:
             self.api_key = os.getenv("FIREBASE_API_KEY")

    def login(self, email, password):
        """Intenta loguear al usuario con Email y Contraseña."""
        if not self.api_key:
            return {"success": False, "error": "FIREBASE_API_KEY not found in secrets or environment variables."}

        url = f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={self.api_key}"
        payload = {
            "email": email,
            "password": password,
            "returnSecureToken": True
        }
        
        response = requests.post(url, json=payload)
        
        if response.status_code == 200:
            return {"success": True, "data": response.json()}
        else:
            error_msg = response.json().get("error", {}).get("message", "Unknown error")
            return {"success": False, "error": error_msg}

    def register_user(self, email, password):
        """Registra un nuevo usuario en Firebase."""
        if not self.api_key:
             return {"success": False, "error": "FIREBASE_API_KEY missing."}
        
        url = f"https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={self.api_key}"
        payload = {
            "email": email,
            "password": password,
            "returnSecureToken": True
        }
        
        response = requests.post(url, json=payload)
        
        if response.status_code == 200:
            data = response.json()
            # Mandamos el mail de verificación apenas se crea la cuenta
            data["verification_sent"] = self.send_verification_email(data.get("idToken", "")).get("success", False)
            return {"success": True, "data": data}
        else:
            error_msg = response.json().get("error", {}).get("message", "Unknown error")
            return {"success": False, "error": error_msg}

    def send_verification_email(self, id_token):
        """Envía el mail con el link para verificar que el email es del usuario."""
        if not self.api_key or not id_token:
            return {"success": False, "error": "Falta API key o token de sesión."}
        url = f"https://identitytoolkit.googleapis.com/v1/accounts:sendOobCode?key={self.api_key}"
        response = requests.post(url, json={"requestType": "VERIFY_EMAIL", "idToken": id_token})
        if response.status_code == 200:
            return {"success": True}
        return {"success": False, "error": response.json().get("error", {}).get("message", "Unknown error")}

    def is_email_verified(self, id_token):
        """Consulta a Firebase si el usuario ya hizo clic en el link de verificación."""
        if not self.api_key or not id_token:
            return False
        url = f"https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={self.api_key}"
        response = requests.post(url, json={"idToken": id_token})
        if response.status_code != 200:
            return False
        users = response.json().get("users", [])
        return bool(users and users[0].get("emailVerified"))

    def reset_password(self, email):
        """Envía un correo de recuperación de contraseña."""
        if not self.api_key:
            return {"success": False, "error": "FIREBASE_API_KEY not found in secrets or environment variables."}

        url = f"https://identitytoolkit.googleapis.com/v1/accounts:sendOobCode?key={self.api_key}"
        payload = {
            "requestType": "PASSWORD_RESET",
            "email": email
        }
        
        response = requests.post(url, json=payload)
        
        if response.status_code == 200:
            return {"success": True}
        else:
            error_msg = response.json().get("error", {}).get("message", "Unknown error")
            return {"success": False, "error": error_msg}
