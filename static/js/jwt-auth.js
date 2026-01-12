/**
 * JWT Authentication Helper
 * Handles token management and API requests with JWT
 */

const JWT_AUTH = {
    ACCESS_TOKEN_KEY: 'jwt_access_token',
    REFRESH_TOKEN_KEY: 'jwt_refresh_token',
    
    /**
     * Get JWT tokens after successful login
     * Call this after Google OAuth login
     */
    async getTokens() {
        try {
            const response = await fetch('/api/get-token', {
                method: 'GET',
                credentials: 'include'
            });
            
            const data = await response.json();
            
            if (data.success) {
                // Store tokens in localStorage
                localStorage.setItem(this.ACCESS_TOKEN_KEY, data.access_token);
                localStorage.setItem(this.REFRESH_TOKEN_KEY, data.refresh_token);
                
                console.log('✅ Tokens obtained successfully');
                return data;
            } else {
                console.error('❌ Error getting tokens:', data.message);
                return null;
            }
        } catch (error) {
            console.error('❌ Error in getTokens:', error);
            return null;
        }
    },
    
    /**
     * Get the access token
     */
    getAccessToken() {
        return localStorage.getItem(this.ACCESS_TOKEN_KEY);
    },
    
    /**
     * Get the refresh token
     */
    getRefreshToken() {
        return localStorage.getItem(this.REFRESH_TOKEN_KEY);
    },
    
    /**
     * Refresh access token using refresh token
     */
    async refreshAccessToken() {
        try {
            const refreshToken = this.getRefreshToken();
            
            if (!refreshToken) {
                console.error('❌ No refresh token available');
                return null;
            }
            
            const response = await fetch('/api/refresh-token', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    refresh_token: refreshToken
                })
            });
            
            const data = await response.json();
            
            if (data.success) {
                // Store new access token
                localStorage.setItem(this.ACCESS_TOKEN_KEY, data.access_token);
                console.log('✅ Access token refreshed');
                return data.access_token;
            } else {
                console.error('❌ Error refreshing token:', data.message);
                // Refresh token might be expired, redirect to login
                this.logout();
                return null;
            }
        } catch (error) {
            console.error('❌ Error in refreshAccessToken:', error);
            return null;
        }
    },
    
    /**
     * Make authenticated API request
     * Automatically handles token refresh if needed
     */
    async request(url, options = {}) {
        const accessToken = this.getAccessToken();
        
        if (!accessToken) {
            console.error('❌ No access token available');
            return null;
        }
        
        // Set up headers with Authorization
        const headers = {
            ...options.headers,
            'Authorization': `Bearer ${accessToken}`
        };
        
        let response = await fetch(url, {
            ...options,
            headers
        });
        
        // If token expired (401), try refreshing
        if (response.status === 401) {
            console.log('⚠️ Token expired, refreshing...');
            const newToken = await this.refreshAccessToken();
            
            if (newToken) {
                // Retry with new token
                headers['Authorization'] = `Bearer ${newToken}`;
                response = await fetch(url, {
                    ...options,
                    headers
                });
            } else {
                // Refresh failed, redirect to login
                this.logout();
                return null;
            }
        }
        
        return response;
    },
    
    /**
     * Make authenticated GET request
     */
    async get(url) {
        const response = await this.request(url, {
            method: 'GET',
            headers: {
                'Content-Type': 'application/json'
            }
        });
        
        if (response) {
            return await response.json();
        }
        return null;
    },
    
    /**
     * Make authenticated POST request
     */
    async post(url, data = {}) {
        const response = await this.request(url, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(data)
        });
        
        if (response) {
            return await response.json();
        }
        return null;
    },
    
    /**
     * Verify token validity
     */
    async verifyToken() {
        try {
            const accessToken = this.getAccessToken();
            
            if (!accessToken) {
                return false;
            }
            
            const response = await fetch('/api/verify-token', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    token: accessToken
                })
            });
            
            const data = await response.json();
            return data.success;
        } catch (error) {
            console.error('❌ Error verifying token:', error);
            return false;
        }
    },
    
    /**
     * Clear tokens and logout
     */
    logout() {
        localStorage.removeItem(this.ACCESS_TOKEN_KEY);
        localStorage.removeItem(this.REFRESH_TOKEN_KEY);
        console.log('✅ Logged out, tokens cleared');
        
        // Redirect to login
        window.location.href = '/login';
    },
    
    /**
     * Initialize JWT after page load
     * Check if tokens exist, if not get them
     */
    async initialize() {
        const token = this.getAccessToken();
        
        if (!token) {
            // No token, get it from server
            await this.getTokens();
        } else {
            // Verify existing token
            const isValid = await this.verifyToken();
            if (!isValid) {
                console.log('⚠️ Token invalid, trying refresh...');
                await this.refreshAccessToken();
            }
        }
    }
};

// Auto-initialize on page load
document.addEventListener('DOMContentLoaded', function() {
    // Uncomment to auto-initialize JWT on every page
    // JWT_AUTH.initialize();
});

/**
 * USAGE EXAMPLES
 */

/*
// 1. Get tokens after OAuth login
await JWT_AUTH.getTokens();

// 2. Make protected API request
const userInfo = await JWT_AUTH.get('/api/protected/user-info');
console.log(userInfo);

// 3. Get user's applications
const apps = await JWT_AUTH.get('/api/protected/applications');
console.log(apps);

// 4. Get all jobs
const jobs = await JWT_AUTH.get('/api/protected/jobs');
console.log(jobs);

// 5. Post request example
const result = await JWT_AUTH.post('/api/some-endpoint', {
    data: 'value'
});

// 6. Logout
JWT_AUTH.logout();

// 7. Manual token refresh
const newToken = await JWT_AUTH.refreshAccessToken();

// 8. Verify token
const isValid = await JWT_AUTH.verifyToken();
*/
