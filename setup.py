from setuptools import setup, find_packages

setup(
    name="scrape-engine",
    version="0.1.0",
    packages=find_packages(),
    install_requires=[
        "httpx>=0.27",
        "selectolax>=0.3",
        "beautifulsoup4>=4.12",
        "rich>=13.0",
        "typer>=0.9",
        "pydantic>=2.0",
        "charset-normalizer>=3.0",
        "lxml>=5.0",
    ],
    extras_require={
        "js": ["playwright>=1.40"],
        "dev": ["pytest>=8.0", "pytest-asyncio>=0.23", "respx>=0.21"],
    },
    entry_points={
        "console_scripts": [
            "scrape-engine=run:app",
        ],
    },
    python_requires=">=3.11",
)
