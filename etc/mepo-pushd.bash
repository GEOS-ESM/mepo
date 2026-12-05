function mepo-pushd () {
    if [ "$#" -gt 1 ]; then
        echo "usage: "
        echo "       mepo-pushd             : pushd to root of mepo project"
        echo "       mepo-pushd <component> : pushd to directory of <component>"
        echo ""
        echo "mepo-pushd accepts only 0 or 1 arguments"
        return 1
    fi
    if [ "$1" = "-h" ]; then
        echo "usage: "
        echo "       mepo-pushd             : pushd to root of mepo project"
        echo "       mepo-pushd <component> : pushd to directory of <component>"
        echo ""
        echo "mepo-pushd accepts only 0 or 1 arguments"
        return 0
    fi
    if [ "$#" -eq 0 ]; then
        output=$(mepo whereis _root)
    else
        output=$(mepo whereis -i "$1")
    fi
    if [ $? -eq 0 ]; then
        pushd "$output"
    fi
}
