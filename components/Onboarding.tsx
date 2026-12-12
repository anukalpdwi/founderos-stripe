import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import {
    ArrowRight, ArrowLeft, Sparkles, User, Briefcase,
    Target, Palette, Check, Zap, Globe
} from 'lucide-react';
import { useAuth } from './AuthContext';

interface OnboardingProps {
    isDark: boolean;
    userId: string;
    onComplete: (data: OnboardingData) => void;
}

interface OnboardingData {
    name: string;
    bio: string;
    current_projects: string;
    expertise: string[];
    content_pillars: string[];
    tone: string;
    platforms: string[];
    posting_frequency: string;
    founder_stage: string;
}

const EXPERTISE_OPTIONS = [
    'AI/ML', 'SaaS', 'Fintech', 'E-commerce', 'DevTools',
    'Marketing', 'Sales', 'Product', 'Design', 'Engineering',
    'Crypto/Web3', 'Healthcare', 'EdTech', 'B2B', 'B2C'
];

const CONTENT_PILLARS = [
    'Founder journey', 'Building in public', 'Product updates',
    'Industry insights', 'Team & culture', 'Growth strategies',
    'Technical deep dives', 'Fundraising', 'Leadership lessons',
    'Productivity tips', 'Failures & learnings', 'Customer stories'
];

const TONE_OPTIONS = [
    { id: 'professional', label: 'Professional', emoji: '💼', desc: 'Polished and authoritative' },
    { id: 'casual', label: 'Casual', emoji: '😊', desc: 'Friendly and approachable' },
    { id: 'witty', label: 'Witty', emoji: '🎭', desc: 'Clever with personality' },
    { id: 'inspirational', label: 'Inspirational', emoji: '✨', desc: 'Motivating and uplifting' },
    { id: 'educational', label: 'Educational', emoji: '📚', desc: 'Teaching and informative' },
];

const PLATFORM_OPTIONS = [
    { id: 'linkedin', label: 'LinkedIn', icon: '🔗' },
    { id: 'twitter', label: 'X/Twitter', icon: '𝕏' },
    { id: 'instagram', label: 'Instagram', icon: '📸' },
    { id: 'facebook', label: 'Facebook', icon: '📘' },
    { id: 'discord', label: 'Discord', icon: '💬' },
];

const FREQUENCY_OPTIONS = [
    { id: 'daily', label: 'Daily', desc: '1+ posts per day' },
    { id: 'frequent', label: 'Frequently', desc: '3-5 posts per week' },
    { id: 'moderate', label: 'Moderate', desc: '1-2 posts per week' },
    { id: 'occasional', label: 'Occasionally', desc: 'A few per month' },
];

const STAGE_OPTIONS = [
    { id: 'idea', label: 'Idea Stage', emoji: '💡', desc: 'Validating the problem & solution' },
    { id: 'pre_revenue', label: 'Pre-revenue', emoji: '🌱', desc: 'Building product, gathering initial users' },
    { id: 'revenue', label: 'Revenue', emoji: '📈', desc: 'Generating cash, finding product-market fit' },
    { id: 'fundraising', label: 'Fundraising', emoji: '💰', desc: 'Actively raising capital to scale' },
];

const Onboarding: React.FC<OnboardingProps> = ({ isDark, userId, onComplete }) => {
    const navigate = useNavigate();
    const { completeOnboarding } = useAuth();
    const [step, setStep] = useState(0);
    const [loading, setLoading] = useState(false);

    const [formData, setFormData] = useState<OnboardingData>({
        name: '',
        bio: '',
        current_projects: '',
        expertise: [],
        content_pillars: [],
        tone: '',
        platforms: [],
        posting_frequency: '',
        founder_stage: ''
    });

    const colors = {
        bg: isDark ? 'bg-[#030305]' : 'bg-gray-50',
        surface: isDark ? 'bg-[#0E0E12]' : 'bg-white',
        border: isDark ? 'border-white/10' : 'border-gray-200',
        text: isDark ? 'text-white' : 'text-gray-900',
        textMuted: isDark ? 'text-white/50' : 'text-gray-500',
        accent: 'text-emerald-500',
    };

    const steps = [
        { icon: Zap, title: 'Your Stage', subtitle: 'Where are you right now?' },
        { icon: User, title: 'About You', subtitle: 'Let\'s personalize your experience' },
        { icon: Briefcase, title: 'Your Work', subtitle: 'What are you building?' },
        { icon: Target, title: 'Content Focus', subtitle: 'What do you want to share?' },
        { icon: Palette, title: 'Your Style', subtitle: 'How should your content sound?' },
        { icon: Globe, title: 'Platforms', subtitle: 'Where do you want to post?' },
    ];

    const toggleArrayItem = (arr: string[], item: string): string[] => {
        return arr.includes(item) ? arr.filter(i => i !== item) : [...arr, item];
    };

    const handleNext = () => {
        if (step < steps.length - 1) {
            setStep(step + 1);
        } else {
            handleComplete();
        }
    };

    const handleBack = () => {
        if (step > 0) setStep(step - 1);
    };

    const handleComplete = async () => {
        setLoading(true);

        try {
            // Save onboarding data to backend
            const token = localStorage.getItem('auth_token');

            await fetch('http://localhost:8000/api/v1/onboarding/complete', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify(formData)
            });

            // Mark onboarding as complete on backend
            await fetch('http://localhost:8000/api/v1/auth/onboarding/complete', {
                method: 'POST',
                headers: {
                    'Authorization': `Bearer ${token}`
                }
            });

            // Mark onboarding complete in frontend context
            completeOnboarding();
            onComplete(formData);
            navigate('/dashboard', { replace: true });
        } catch (err) {
            console.error('Failed to save onboarding data:', err);
            // Still proceed - can retry later
            completeOnboarding();
            onComplete(formData);
            navigate('/dashboard', { replace: true });
        } finally {
            setLoading(false);
        }
    };

    const canProceed = () => {
        switch (step) {
            case 0: return formData.founder_stage !== '';
            case 1: return formData.name.trim().length >= 2;
            case 2: return formData.bio.trim().length >= 10;
            case 3: return formData.content_pillars.length >= 1;
            case 4: return formData.tone !== '';
            case 5: return formData.platforms.length >= 1;
            default: return true;
        }
    };

    const renderStep = () => {
        switch (step) {
            case 0:
                return (
                    <div className="space-y-4">
                        <p className={`text-sm ${colors.textMuted} mb-4`}>
                            This helps Jarvis prioritize the right agents for your current needs:
                        </p>
                        <div className="space-y-3">
                            {STAGE_OPTIONS.map((stageOption) => (
                                <button
                                    key={stageOption.id}
                                    onClick={() => setFormData({ ...formData, founder_stage: stageOption.id })}
                                    className={`w-full px-4 py-4 rounded-xl text-left transition-all flex items-center gap-4 ${formData.founder_stage === stageOption.id
                                            ? 'bg-emerald-500 text-white'
                                            : `${colors.surface} border ${colors.border} ${colors.text} hover:border-emerald-500`
                                        }`}
                                >
                                    <span className="text-3xl">{stageOption.emoji}</span>
                                    <div>
                                        <div className="font-semibold">{stageOption.label}</div>
                                        <div className={`text-xs ${formData.founder_stage === stageOption.id ? 'text-white/70' : colors.textMuted}`}>
                                            {stageOption.desc}
                                        </div>
                                    </div>
                                    {formData.founder_stage === stageOption.id && (
                                        <Check className="ml-auto w-5 h-5" />
                                    )}
                                </button>
                            ))}
                        </div>
                    </div>
                );

            case 1:
                return (
                    <div className="space-y-6">
                        <div>
                            <label className={`block text-sm font-medium mb-2 ${colors.text}`}>
                                What's your name? <span className="text-emerald-500">*</span>
                            </label>
                            <input
                                type="text"
                                value={formData.name}
                                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                                placeholder="e.g., Alex Chen"
                                className={`w-full px-4 py-3 rounded-xl border ${colors.border} ${colors.surface} ${colors.text} focus:ring-2 focus:ring-emerald-500 focus:border-transparent transition-all`}
                            />
                        </div>

                        <div>
                            <label className={`block text-sm font-medium mb-2 ${colors.text}`}>
                                Your expertise (select all that apply)
                            </label>
                            <div className="flex flex-wrap gap-2">
                                {EXPERTISE_OPTIONS.map((exp) => (
                                    <button
                                        key={exp}
                                        onClick={() => setFormData({ ...formData, expertise: toggleArrayItem(formData.expertise, exp) })}
                                        className={`px-3 py-1.5 rounded-full text-sm font-medium transition-all ${formData.expertise.includes(exp)
                                                ? 'bg-emerald-500 text-white'
                                                : `${colors.surface} border ${colors.border} ${colors.text} hover:border-emerald-500`
                                            }`}
                                    >
                                        {exp}
                                    </button>
                                ))}
                            </div>
                        </div>
                    </div>
                );

            case 2:
                return (
                    <div className="space-y-6">
                        <div>
                            <label className={`block text-sm font-medium mb-2 ${colors.text}`}>
                                Tell us about yourself <span className="text-emerald-500">*</span>
                            </label>
                            <textarea
                                value={formData.bio}
                                onChange={(e) => setFormData({ ...formData, bio: e.target.value })}
                                placeholder="I'm a founder building..."
                                rows={3}
                                className={`w-full px-4 py-3 rounded-xl border ${colors.border} ${colors.surface} ${colors.text} focus:ring-2 focus:ring-emerald-500 focus:border-transparent transition-all resize-none`}
                            />
                            <p className={`text-xs mt-1 ${colors.textMuted}`}>
                                This helps our AI write content that sounds like you.
                            </p>
                        </div>

                        <div>
                            <label className={`block text-sm font-medium mb-2 ${colors.text}`}>
                                What are you currently building/working on?
                            </label>
                            <input
                                type="text"
                                value={formData.current_projects}
                                onChange={(e) => setFormData({ ...formData, current_projects: e.target.value })}
                                placeholder="e.g., An AI-powered productivity app for teams"
                                className={`w-full px-4 py-3 rounded-xl border ${colors.border} ${colors.surface} ${colors.text} focus:ring-2 focus:ring-emerald-500 focus:border-transparent transition-all`}
                            />
                        </div>
                    </div>
                );

            case 3:
                return (
                    <div className="space-y-4">
                        <p className={`text-sm ${colors.textMuted}`}>
                            Select the topics you want to share about (pick at least 1):
                        </p>
                        <div className="grid grid-cols-2 gap-2">
                            {CONTENT_PILLARS.map((pillar) => (
                                <button
                                    key={pillar}
                                    onClick={() => setFormData({ ...formData, content_pillars: toggleArrayItem(formData.content_pillars, pillar) })}
                                    className={`px-3 py-2.5 rounded-xl text-sm font-medium text-left transition-all ${formData.content_pillars.includes(pillar)
                                            ? 'bg-emerald-500 text-white'
                                            : `${colors.surface} border ${colors.border} ${colors.text} hover:border-emerald-500`
                                        }`}
                                >
                                    {pillar}
                                </button>
                            ))}
                        </div>
                    </div>
                );

            case 4:
                return (
                    <div className="space-y-4">
                        <p className={`text-sm ${colors.textMuted} mb-4`}>
                            How should your content sound?
                        </p>
                        <div className="space-y-3">
                            {TONE_OPTIONS.map((tone) => (
                                <button
                                    key={tone.id}
                                    onClick={() => setFormData({ ...formData, tone: tone.id })}
                                    className={`w-full px-4 py-4 rounded-xl text-left transition-all flex items-center gap-4 ${formData.tone === tone.id
                                            ? 'bg-emerald-500 text-white'
                                            : `${colors.surface} border ${colors.border} ${colors.text} hover:border-emerald-500`
                                        }`}
                                >
                                    <span className="text-2xl">{tone.emoji}</span>
                                    <div>
                                        <div className="font-semibold">{tone.label}</div>
                                        <div className={`text-xs ${formData.tone === tone.id ? 'text-white/70' : colors.textMuted}`}>
                                            {tone.desc}
                                        </div>
                                    </div>
                                    {formData.tone === tone.id && (
                                        <Check className="ml-auto w-5 h-5" />
                                    )}
                                </button>
                            ))}
                        </div>

                        <div className="pt-4">
                            <label className={`block text-sm font-medium mb-2 ${colors.text}`}>
                                How often do you want to post?
                            </label>
                            <div className="grid grid-cols-2 gap-2">
                                {FREQUENCY_OPTIONS.map((freq) => (
                                    <button
                                        key={freq.id}
                                        onClick={() => setFormData({ ...formData, posting_frequency: freq.id })}
                                        className={`px-3 py-2.5 rounded-xl text-sm text-left transition-all ${formData.posting_frequency === freq.id
                                                ? 'bg-emerald-500/20 border-emerald-500 text-emerald-500 border'
                                                : `${colors.surface} border ${colors.border} ${colors.text} hover:border-emerald-500`
                                            }`}
                                    >
                                        <div className="font-medium">{freq.label}</div>
                                        <div className={`text-xs ${colors.textMuted}`}>{freq.desc}</div>
                                    </button>
                                ))}
                            </div>
                        </div>
                    </div>
                );

            case 5:
                return (
                    <div className="space-y-4">
                        <p className={`text-sm ${colors.textMuted} mb-4`}>
                            Where do you want to publish? (select all that apply)
                        </p>
                        <div className="space-y-3">
                            {PLATFORM_OPTIONS.map((platform) => (
                                <button
                                    key={platform.id}
                                    onClick={() => setFormData({ ...formData, platforms: toggleArrayItem(formData.platforms, platform.id) })}
                                    className={`w-full px-4 py-4 rounded-xl text-left transition-all flex items-center gap-4 ${formData.platforms.includes(platform.id)
                                            ? 'bg-emerald-500 text-white'
                                            : `${colors.surface} border ${colors.border} ${colors.text} hover:border-emerald-500`
                                        }`}
                                >
                                    <span className="text-2xl w-8 text-center">{platform.icon}</span>
                                    <span className="font-semibold">{platform.label}</span>
                                    {formData.platforms.includes(platform.id) && (
                                        <Check className="ml-auto w-5 h-5" />
                                    )}
                                </button>
                            ))}
                        </div>
                    </div>
                );

            default:
                return null;
        }
    };

    return (
        <div className={`min-h-screen flex items-center justify-center p-4 ${colors.bg}`}>
            {/* Background effects */}
            <div className="fixed inset-0 pointer-events-none overflow-hidden">
                <div className={`absolute -top-[20%] -right-[10%] w-[800px] h-[800px] rounded-full blur-[120px] opacity-[0.08] bg-emerald-500`} />
                <div className={`absolute bottom-[10%] -left-[10%] w-[600px] h-[600px] rounded-full blur-[100px] opacity-[0.06] bg-blue-500`} />
            </div>

            <motion.div
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                className={`relative w-full max-w-lg ${colors.surface} rounded-3xl border ${colors.border} shadow-2xl overflow-hidden`}
            >
                {/* Header */}
                <div className="p-6 pb-0">
                    <div className="flex items-center gap-3 mb-6">
                        <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500 to-emerald-600 flex items-center justify-center">
                            <Zap className="w-5 h-5 text-white" />
                        </div>
                        <div>
                            <h1 className={`font-bold text-lg ${colors.text}`}>Welcome to FounderOS</h1>
                            <p className={`text-xs ${colors.textMuted}`}>Let's personalize your AI</p>
                        </div>
                    </div>

                    {/* Progress bar */}
                    <div className="flex gap-1.5 mb-6">
                        {steps.map((_, i) => (
                            <div
                                key={i}
                                className={`flex-1 h-1 rounded-full transition-all duration-300 ${i <= step ? 'bg-emerald-500' : isDark ? 'bg-white/10' : 'bg-gray-200'
                                    }`}
                            />
                        ))}
                    </div>

                    {/* Step indicator */}
                    <div className="flex items-center gap-3 mb-4">
                        <div className={`w-10 h-10 rounded-xl ${isDark ? 'bg-white/5' : 'bg-gray-100'} flex items-center justify-center`}>
                            {React.createElement(steps[step].icon, { className: 'w-5 h-5 text-emerald-500' })}
                        </div>
                        <div>
                            <h2 className={`font-semibold ${colors.text}`}>{steps[step].title}</h2>
                            <p className={`text-xs ${colors.textMuted}`}>{steps[step].subtitle}</p>
                        </div>
                        <div className={`ml-auto text-xs font-medium ${colors.textMuted}`}>
                            {step + 1}/{steps.length}
                        </div>
                    </div>
                </div>

                {/* Content */}
                <div className="p-6 pt-2 min-h-[320px]">
                    <AnimatePresence mode="wait">
                        <motion.div
                            key={step}
                            initial={{ opacity: 0, x: 20 }}
                            animate={{ opacity: 1, x: 0 }}
                            exit={{ opacity: 0, x: -20 }}
                            transition={{ duration: 0.2 }}
                        >
                            {renderStep()}
                        </motion.div>
                    </AnimatePresence>
                </div>

                {/* Footer */}
                <div className={`p-6 pt-0 flex gap-3`}>
                    {step > 0 && (
                        <button
                            onClick={handleBack}
                            className={`px-5 py-3 rounded-xl font-medium border ${colors.border} ${colors.text} hover:bg-gray-500/10 transition-all flex items-center gap-2`}
                        >
                            <ArrowLeft className="w-4 h-4" />
                            Back
                        </button>
                    )}

                    <button
                        onClick={handleNext}
                        disabled={!canProceed() || loading}
                        className={`flex-1 px-5 py-3 rounded-xl font-bold transition-all flex items-center justify-center gap-2 ${canProceed()
                                ? 'bg-emerald-500 text-white hover:bg-emerald-600 shadow-lg shadow-emerald-500/25'
                                : `${isDark ? 'bg-white/5 text-white/30' : 'bg-gray-100 text-gray-400'} cursor-not-allowed`
                            }`}
                    >
                        {loading ? (
                            <>
                                <div className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                                Saving...
                            </>
                        ) : step === steps.length - 1 ? (
                            <>
                                <Sparkles className="w-4 h-4" />
                                Complete Setup
                            </>
                        ) : (
                            <>
                                Continue
                                <ArrowRight className="w-4 h-4" />
                            </>
                        )}
                    </button>
                </div>
            </motion.div>
        </div>
    );
};

export default Onboarding;
