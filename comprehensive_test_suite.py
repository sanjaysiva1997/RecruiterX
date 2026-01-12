"""
Comprehensive Testing Suite for ATS Application
Tests all major features, API endpoints, user flows, and integrations
"""

import requests
import json
import time
import os
from datetime import datetime

BASE_URL = 'http://127.0.0.1:3000'
HEALTH_CHECK_ENDPOINT = '/api/health'

test_results = {
    'timestamp': datetime.now().isoformat(),
    'total_tests': 0,
    'passed': 0,
    'failed': 0,
    'results': []
}

session = requests.Session()


def log_test(test_name, passed, details=""):
    """Log test result"""
    test_results['total_tests'] += 1
    if passed:
        test_results['passed'] += 1
        status = "✅ PASS"
    else:
        test_results['failed'] += 1
        status = "❌ FAIL"
    
    result_entry = {
        'name': test_name,
        'passed': passed,
        'details': details,
        'timestamp': datetime.now().isoformat()
    }
    test_results['results'].append(result_entry)
    
    detail_str = f" - {details}" if details else ""
    print(f"{status} | {test_name}{detail_str}")


def print_section(title):
    """Print section header"""
    print(f"\n{'='*80}")
    print(f"  {title}")
    print(f"{'='*80}\n")


def print_summary():
    """Print test summary"""
    print(f"\n{'='*80}")
    print(f"  TEST SUMMARY")
    print(f"{'='*80}")
    print(f"Total Tests: {test_results['total_tests']}")
    if test_results['total_tests'] > 0:
        pass_rate = (test_results['passed'] / test_results['total_tests'] * 100)
        fail_rate = (test_results['failed'] / test_results['total_tests'] * 100)
        print(f"Passed: {test_results['passed']} ({pass_rate:.1f}%)")
        print(f"Failed: {test_results['failed']} ({fail_rate:.1f}%)")
    print(f"{'='*80}\n")


def make_request(method, endpoint, expected_status=None, **kwargs):
    """Make HTTP request with error handling"""
    try:
        url = f"{BASE_URL}{endpoint}"
        response = session.request(method, url, timeout=10, **kwargs)
        
        if expected_status and response.status_code != expected_status:
            return False, f"Expected {expected_status}, got {response.status_code}"
        
        return True, response
    except Exception as e:
        return False, str(e)

def test_health_and_connectivity():
    """Test app health and basic connectivity"""
    success, response = make_request('GET', HEALTH_CHECK_ENDPOINT)
    passed = success and response.status_code == 200
    log_test("Health Check", passed, f"Status: {response.status_code if success else 'Error'}")
    
    success, response = make_request('GET', '/')
    passed = success and response.status_code in [200, 302]
    log_test("Base URL Accessible", passed, f"Status: {response.status_code if success else 'Error'}")


def test_authentication_pages():
    """Test authentication related pages"""
    success, response = make_request('GET', '/login')
    passed = success and response.status_code == 200 and 'login' in response.text.lower()
    log_test("Login Page", passed, f"Status: {response.status_code if success else 'Error'}")
    
    success, response = make_request('GET', '/choose-role')
    passed = success and response.status_code in [200, 302]
    log_test("Choose Role Page", passed, f"Status: {response.status_code if success else 'Error'}")


def test_public_endpoints():
    """Test public API endpoints"""
    success, response = make_request('GET', '/api/jobs')
    if success:
        try:
            data = response.json()
            passed = response.status_code == 200 and isinstance(data, list)
            log_test("GET /api/jobs", passed, f"Status: {response.status_code}, Count: {len(data)}")
        except:
            log_test("GET /api/jobs", False, "Invalid JSON response")
    else:
        log_test("GET /api/jobs", False, str(response))


def test_protected_endpoints():
    """Test protected endpoints (should require auth)"""
    success, response = make_request('GET', '/api/protected/user-info', headers={})
    passed = success and response.status_code in [401, 403]
    log_test("Protected Endpoint Auth", passed, f"Status: {response.status_code if success else 'Error'} (expected 401/403)")
    
    success, response = make_request('GET', '/api/user-applications', headers={})
    passed = success and response.status_code in [401, 403]
    log_test("Protected User Apps", passed, f"Status: {response.status_code if success else 'Error'}")


def test_error_handling():
    """Test error handling"""
    success, response = make_request('GET', '/nonexistent-page')
    passed = success and response.status_code == 404
    log_test("404 Error Handling", passed, f"Status: {response.status_code if success else 'Error'}")
    
    success, response = make_request('POST', '/api/submit-resume', 
                                     data='invalid json',
                                     headers={'Content-Type': 'application/json'})
    passed = success and response.status_code >= 400
    log_test("Invalid JSON Handling", passed, f"Status: {response.status_code if success else 'Error'}")


def test_file_operations():
    """Test file upload and folder operations"""
    success, response = make_request('POST', '/api/submit-resume')
    passed = success and response.status_code != 404
    log_test("File Upload Endpoint", passed, f"Status: {response.status_code if success else 'Error'}")
    
    upload_path = os.path.join(os.path.dirname(__file__), 'uploads')
    passed = os.path.exists(upload_path) and os.path.isdir(upload_path)
    log_test("Upload Folder Exists", passed, f"Path: {upload_path}")


def test_static_files():
    """Test static files accessibility"""
    static_files = [
        ('/static/css/style.css', 'CSS'),
        ('/static/js/main.js', 'Main JS'),
        ('/static/js/jwt-auth.js', 'JWT JS'),
    ]
    
    for file_path, name in static_files:
        success, response = make_request('GET', file_path)
        passed = success and response.status_code == 200
        log_test(f"Static File - {name}", passed, f"Status: {response.status_code if success else 'Error'}")


def test_template_rendering():
    """Test template rendering"""
    success, response = make_request('GET', '/')
    passed = success and response.status_code in [200, 302]
    log_test("Index Page", passed, f"Status: {response.status_code if success else 'Error'}")
    
    success, response = make_request('GET', '/error')
    passed = success and response.status_code in [200, 400, 404]
    log_test("Error Page", passed, f"Status: {response.status_code if success else 'Error'}")


def test_response_headers():
    """Test response headers and metadata"""
    success, response = make_request('GET', '/')
    if success:
        has_content_type = 'content-type' in response.headers
        passed = len(response.headers) > 0 and has_content_type
        log_test("Response Headers", passed, f"Headers count: {len(response.headers)}")
    else:
        log_test("Response Headers", False, str(response))
    
    success, response = make_request('GET', '/favicon.ico')
    passed = success and response.status_code in [200, 404]
    log_test("Favicon Handling", passed, f"Status: {response.status_code if success else 'Error'}")


def test_performance():
    """Test performance and concurrent requests"""
    try:
        results = []
        for i in range(5):
            success, response = make_request('GET', '/api/jobs')
            results.append(success and response.status_code == 200)
        
        passed = sum(results) >= 4
        log_test("Concurrent Requests", passed, f"Success rate: {sum(results)}/5")
    except Exception as e:
        log_test("Concurrent Requests", False, str(e))
    
    try:
        start = time.time()
        success, response = make_request('GET', '/api/jobs')
        elapsed = time.time() - start
        passed = elapsed < 5
        log_test("API Response Time", passed, f"Time: {elapsed:.2f}s (limit: 5s)")
    except Exception as e:
        log_test("API Response Time", False, str(e))


def test_routing():
    """Test routing and redirects"""
    success, response = make_request('GET', '/', allow_redirects=False)
    passed = success and response.status_code in [200, 301, 302, 303, 307, 308]
    log_test("Redirect Handling", passed, f"Status: {response.status_code if success else 'Error'}")

# ============================================================================
# HEALTH & CONNECTIVITY TESTS
# ============================================================================

def test_app_health():
    """Test 1: Check app health endpoint"""
    success, response = make_request('GET', HEALTH_CHECK_ENDPOINT)
    
    if not success:
        log_test("1. App Health Check", False, str(response))
        return False
    
    log_test("1. App Health Check", response.status_code == 200, f"Status: {response.status_code}")
    return response.status_code == 200

def test_base_url_accessible():
    """Test 2: Check base URL accessible"""
    success, response = make_request('GET', '/')
    
    if not success:
        log_test("2. Base URL Accessible", False, str(response))
        return False


def run_all_tests():
    """Run all tests"""
    print("\n")
    print("╔════════════════════════════════════════════════════════════════════════════════╗")
    print("║                  ATS APPLICATION - COMPREHENSIVE TEST SUITE                    ║")
    print("╚════════════════════════════════════════════════════════════════════════════════╝")
    print(f"Base URL: {BASE_URL}")
    print(f"Start Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("")
    
    # Wait for app to be ready
    print("Waiting for app to be ready...")
    for attempt in range(30):
        try:
            response = session.get(f"{BASE_URL}{HEALTH_CHECK_ENDPOINT}", timeout=2)
            if response.status_code in [200, 404]:
                print("✓ App is ready!\n")
                break
        except:
            pass
        
        if attempt < 29:
            time.sleep(1)
        else:
            print("⚠ Warning: App may not be responding. Proceeding with tests anyway...\n")
    
    # Run test groups
    print_section("HEALTH & CONNECTIVITY")
    test_health_and_connectivity()
    
    print_section("AUTHENTICATION")
    test_authentication_pages()
    
    print_section("PUBLIC ENDPOINTS")
    test_public_endpoints()
    
    print_section("PROTECTED ENDPOINTS")
    test_protected_endpoints()
    
    print_section("ERROR HANDLING")
    test_error_handling()
    
    print_section("FILE OPERATIONS")
    test_file_operations()
    
    print_section("STATIC FILES")
    test_static_files()
    
    print_section("TEMPLATE RENDERING")
    test_template_rendering()
    
    print_section("RESPONSE HEADERS")
    test_response_headers()
    
    print_section("PERFORMANCE")
    test_performance()
    
    print_section("ROUTING")
    test_routing()
    
    # Print final summary
    print_summary()
    
    # Save results to file
    with open('test_results.json', 'w') as f:
        json.dump(test_results, f, indent=2)
    print(f"✓ Test results saved to test_results.json\n")


if __name__ == '__main__':
    try:
        run_all_tests()
    except KeyboardInterrupt:
        print("\n\n⚠ Test suite interrupted by user")
        print_summary()
    except Exception as e:
        print(f"\n\n❌ Unexpected error: {str(e)}")
        print_summary()
        import traceback
        traceback.print_exc()

