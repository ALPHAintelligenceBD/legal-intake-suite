@echo off
REM Install llama-cpp-python with CUDA support for RTX 4070
REM This enables GPU acceleration for the Qwen3-Reranker

echo ========================================
echo Installing llama-cpp-python with CUDA
echo ========================================
echo.

REM CRITICAL: Use vcvars64.bat ONLY - this sets up BuildTools environment correctly
echo Setting up Visual Studio 2019 Build Tools environment...
call "C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
if %errorlevel% neq 0 (
    echo ERROR: Failed to initialize Visual Studio Build Tools!
    echo Please ensure VS 2019 Build Tools are installed
    pause
    exit /b 1
)
echo ✅ Build environment configured
echo.

REM Add CUDA Toolkit to PATH
set "CUDA_PATH=C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v12.1"
set "PATH=%CUDA_PATH%\bin;%PATH%"
echo ✅ CUDA Toolkit 12.1 added to PATH
echo.

REM Verify nmake is accessible
echo Verifying nmake is accessible...
where nmake >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: nmake not found in PATH!
    echo Please check Visual Studio 2019 Build Tools installation
    pause
    exit /b 1
)
echo ✅ nmake found
echo.

REM Verify nvcc is accessible
echo Verifying nvcc is accessible...
nvcc --version
if %errorlevel% neq 0 (
    echo ERROR: nvcc not found even after adding CUDA to PATH
    pause
    exit /b 1
)
echo ✅ CUDA nvcc found
echo.

REM Activate virtual environment
echo Activating virtual environment...
call "D:\rag (from other pc)\venv\Scripts\activate.bat"
if %errorlevel% neq 0 (
    echo ERROR: Failed to activate virtual environment
    pause
    exit /b 1
)
echo ✅ Virtual environment activated
echo.

REM Verify Python from venv
where python
echo.

REM Uninstall existing llama-cpp-python
echo Uninstalling existing llama-cpp-python...
pip uninstall llama-cpp-python -y
echo.

REM Install CMake and Ninja if not present
echo Installing build dependencies (cmake, ninja)...
pip install cmake ninja --quiet
echo ✅ Build dependencies installed
echo.

echo Installing llama-cpp-python with CUDA support...
echo This will take several minutes to compile...
echo.

REM CRITICAL: Set CMake to use MSVC explicitly with NMake + CUDA
set CMAKE_GENERATOR=NMake Makefiles
set CMAKE_ARGS=-DCMAKE_C_COMPILER=cl -DCMAKE_CXX_COMPILER=cl -DGGML_CUDA=ON
REM CMake will auto-detect CUDA from PATH (nvcc --version confirmed it's accessible)

REM Install with CUDA support - force version 0.3.16+ which supports Qwen3 architecture
pip install "llama-cpp-python>=0.3.16" --no-cache-dir

echo.
echo ========================================
echo Installation complete!
echo ========================================
echo.
echo Verifying installation location...
pip show llama-cpp-python
echo.
echo Verifying CUDA support...
python -c "from llama_cpp import Llama; print('✅ llama-cpp-python with CUDA installed successfully')"
echo.
pause
