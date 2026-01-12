let allApplications = [];
let currentSelectedApp = null;

document.addEventListener('DOMContentLoaded', function() {
    console.log('Applications page loaded');
    loadApplications();
    setupEventListeners();
});

function setupEventListeners() {
    // Search functionality
    const searchInput = document.getElementById('searchInput');
    if (searchInput) {
        searchInput.addEventListener('input', function() {
            filterApplications(this.value);
        });
    }

    // Back button
    const backBtn = document.getElementById('backBtn');
    if (backBtn) {
        backBtn.addEventListener('click', function() {
            showListView();
        });
    }

    // Application card click handlers
    setupApplicationCardListeners();
}

function setupApplicationCardListeners() {
    const cards = document.querySelectorAll('.app-card');
    console.log('Setting up listeners for', cards.length, 'application cards');
    cards.forEach(card => {
        card.addEventListener('click', function() {
            // Remove active class from all cards
            cards.forEach(c => c.classList.remove('active'));
            
            // Add active class to clicked card
            this.classList.add('active');
            
            const appId = this.getAttribute('data-app-id');
            const app = allApplications.find(a => String(a.id) === String(appId));
            if (app) {
                showDetailView(app);
            } else {
                console.error('Application not found in allApplications for ID:', appId);
            }
        });
    });
}

async function loadApplications() {
    try {
        console.log('Loading applications from API...');
        const response = await fetch('/api/applications');
        const result = await response.json();

        console.log('API Response:', result);
        
        if (result.success && result.data) {
            allApplications = result.data;
            console.log('Total applications loaded:', allApplications.length);
            console.log('Applications:', allApplications);
            
            // Re-setup event listeners after loading
            setTimeout(() => {
                setupApplicationCardListeners();
            }, 100);
        } else {
            console.error('Failed to load applications:', result);
            allApplications = [];
        }
    } catch (error) {
        console.error('Error loading applications:', error);
        allApplications = [];
    }
}

function filterApplications(searchTerm) {
    const searchLower = searchTerm.toLowerCase();
    const applicationsList = document.getElementById('applicationsList');
    const cards = applicationsList.querySelectorAll('.app-card');

    let visibleCount = 0;
    cards.forEach(card => {
        const jobTitle = card.querySelector('.app-card-title h3')?.textContent || '';
        const company = card.querySelector('.company-badge')?.textContent || '';
        const status = card.querySelector('.status-badge')?.textContent || '';

        const matches = jobTitle.toLowerCase().includes(searchLower) ||
                       company.toLowerCase().includes(searchLower) ||
                       status.toLowerCase().includes(searchLower);

        card.style.display = matches ? 'block' : 'none';
        if (matches) visibleCount++;
    });

    console.log(`Found ${visibleCount} matching applications`);
}

function showDetailView(application) {
    currentSelectedApp = application;

    // Show details panel
    const detailsSection = document.getElementById('detailsSection');
    detailsSection.style.display = 'block';

    // Update candidate info
    document.getElementById('detailName').textContent = application.applicant_name;
    document.getElementById('detailEmail').textContent = application.applicant_email;
    document.getElementById('detailContact').textContent = application.applicant_contact;
    document.getElementById('detailStatus').textContent = application.application_status;

    // Update job info
    const job = application.jobs || {};
    document.getElementById('detailJobTitle').textContent = job.title || 'N/A';
    document.getElementById('detailJobCompany').textContent = job.company || 'N/A';
    document.getElementById('detailJobLocation').textContent = job.location || 'N/A';
    document.getElementById('detailJobType').textContent = job.job_type || 'N/A';
    document.getElementById('detailJobSalary').textContent = job.salary || 'N/A';

    // Set resume link
    const resumeLink = document.getElementById('resumeLink');
    if (application.resume_url) {
        resumeLink.href = application.resume_url;
    }

    // Load analysis (try localStorage first)
    loadAnalysis(application);

    // Scroll into view on mobile
    if (window.innerWidth <= 768) {
        detailsSection.scrollIntoView({ behavior: 'smooth' });
    }
}

function loadAnalysis(application) {
    const analysisContent = document.getElementById('analysisContent');
    const analysisLoading = document.getElementById('analysisLoading');

    // Check if analysis data exists in the application object
    const analysis = application.analysis;
    
    if (analysis && analysis.length > 0) {
        // Use the analysis data from the application
        displayAnalysis(analysis[0]);
        return;
    }

    // If no analysis available, show loading state
    analysisLoading.style.display = 'block';
    analysisContent.style.display = 'none';
    
    // Show message that analysis is not yet available
    console.log('No analysis data available for this application');
}

function displayAnalysis(analysis) {
    const analysisContent = document.getElementById('analysisContent');
    const analysisLoading = document.getElementById('analysisLoading');

    analysisLoading.style.display = 'none';
    analysisContent.style.display = 'block';

    // Display overall score
    const overallScore = analysis.overall_score || 'N/A';
    document.getElementById('overallScore').textContent = overallScore + '%';
    document.getElementById('overallScore').style.backgroundColor = getScoreColor(overallScore);

    // Display breakdown scores if available
    if (analysis.score_breakdown) {
        const breakdown = analysis.score_breakdown;
        document.getElementById('scoreExperience').textContent = (breakdown.experience || 'N/A') + (typeof breakdown.experience === 'number' ? '%' : '');
        document.getElementById('scoreTechnical').textContent = (breakdown.technical_skills || 'N/A') + (typeof breakdown.technical_skills === 'number' ? '%' : '');
        document.getElementById('scoreAchievements').textContent = (breakdown.achievements || 'N/A') + (typeof breakdown.achievements === 'number' ? '%' : '');
        document.getElementById('scoreEducation').textContent = (breakdown.education || 'N/A') + (typeof breakdown.education === 'number' ? '%' : '');
    }

    // Display reasoning if available
    if (analysis.fit_reasoning) {
        const reasoningDiv = document.getElementById('fitReasoning');
        if (reasoningDiv) {
            reasoningDiv.textContent = analysis.fit_reasoning;
        }
    }
}

function getScoreColor(score) {
    if (typeof score !== 'number') score = parseFloat(score);
    if (isNaN(score)) return '#ccc';
    if (score >= 80) return '#4CAF50'; // Green
    if (score >= 60) return '#FFC107'; // Yellow
    if (score >= 40) return '#FF9800'; // Orange
    return '#f44336'; // Red
}

function showListView() {
    const detailsSection = document.getElementById('detailsSection');
    detailsSection.style.display = 'none';
}
